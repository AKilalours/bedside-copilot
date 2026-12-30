import { readFileSync } from "node:fs";
import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";
import type { Admission, Hospital, Listed } from "../lib";

const load = <T,>(name: string): T => JSON.parse(readFileSync(`data/${name}.json`, "utf8"));
const all = load<Listed[]>("index").map((x) => load<Admission>(x.id));
const pick = (test: (a: Admission) => boolean) => all.find(test) as Admission;
const titles = load<Hospital>("hospital").notes; // wording differs between hospitals
const plain = pick((a) => a.differences.length === 0);
const flagged = pick((a) => a.notes.discharge.some((s) => s.disagreements.length > 0));

const sentence = (page: Page, i: number) => page.locator(".sentence").nth(i);
const side = (page: Page) => page.getByRole("complementary");

test("clicking any sentence shows its own sources", async ({ page }) => {
  await page.goto(`/${plain.id}/`);
  for (const [i, s] of plain.notes.discharge.entries()) {
    await sentence(page, i).click();
    await expect(side(page).locator(".quote")).toHaveText(s.text);
    await expect(side(page).locator(".source")).toHaveCount(s.sources.length);
  }
});

test("the original record behind a lab sentence can be opened", async ({ page }) => {
  await page.goto(`/${plain.id}/`);
  const i = plain.notes.discharge.findIndex((s) => s.sources.some((r) => r.includes("/OBX-")));
  const ref = plain.notes.discharge[i]!.sources.find((r) => r.includes("/OBX-"))!;
  await sentence(page, i).click();
  const card = side(page).locator(".source", { hasText: "HL7 v2" }).first();
  await card.getByText("Original record").click();
  await expect(card.locator("pre")).toHaveText(plain.sources[ref]!.raw);
});

test("a timeline entry shows its record", async ({ page }) => {
  await page.goto(`/${plain.id}/`);
  await page.locator(".timeline button.procedure").first().click();
  await expect(side(page).locator(".source")).toHaveCount(1);
  await expect(side(page)).toContainText("Procedure");
});

test("a whole note can be reviewed and copied with the keyboard only", async ({ page, context }) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await page.goto(`/${plain.id}/`);
  const copy = page.getByRole("button", { name: "Copy reviewed note" });
  await expect(copy).toBeDisabled();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "Skip to the note" })).toBeFocused();
  await page.keyboard.press("Enter");
  for (let i = 0; i < 6 && !(await sentence(page, 0).evaluate((e) => e === document.activeElement)); i++) {
    await page.keyboard.press("Tab");
  }
  await expect(sentence(page, 0)).toBeFocused();
  await page.keyboard.press("e");
  await page.keyboard.press("ControlOrMeta+a");
  await page.keyboard.type("My own opening line.");
  await page.keyboard.press("Enter");
  await expect(sentence(page, 1)).toBeFocused();
  await page.keyboard.press("x");
  const n = plain.notes.discharge.length;
  for (let i = 2; i < n; i++) {
    await expect(sentence(page, i)).toBeFocused();
    await page.keyboard.press("a");
  }
  await expect(page.getByText(`${n} of ${n} reviewed`)).toBeVisible();
  await copy.focus();
  await page.keyboard.press("Enter");
  await expect(page.locator(".status")).toHaveText("Reviewed note copied.");
  const text = await page.evaluate(() => navigator.clipboard.readText());
  expect(text).toContain("My own opening line.");
  expect(text).not.toContain(plain.notes.discharge[0]!.text);
  expect(text).not.toContain(plain.notes.discharge[1]!.text);
  for (const s of plain.notes.discharge.slice(2)) expect(text).toContain(s.text);
});

test("edit can be cancelled, saved on the last open sentence, and undone", async ({ page }) => {
  await page.goto(`/${plain.id}/`);
  await sentence(page, 0).click();
  await page.keyboard.press("e");
  await page.keyboard.type("zzz");
  await page.keyboard.press("Escape");
  await expect(sentence(page, 0)).toBeFocused();
  await expect(sentence(page, 0)).toHaveText(plain.notes.discharge[0]!.text);
  const n = plain.notes.discharge.length;
  for (let i = 0; i < n - 1; i++) await page.keyboard.press("a");
  await page.keyboard.press("e");
  await page.keyboard.type(" Seen again.");
  await page.keyboard.press("Enter");
  await expect(sentence(page, n - 1)).toBeFocused();
  await expect(sentence(page, n - 1)).toContainText("Edited by you");
  await page.keyboard.press("u");
  await expect(page.getByText(`${n - 1} of ${n} reviewed`)).toBeVisible();
  await expect(sentence(page, n - 1)).toHaveText(plain.notes.discharge[n - 1]!.text);
});

test("only the matching timeline entry is highlighted", async ({ page }) => {
  await page.goto(`/${plain.id}/`);
  const message = plain.timeline.find((e) => e.text.startsWith("Moved to"))!.sources.find((r) => !r.startsWith("Encounter/"))!;
  await sentence(page, plain.notes.discharge.findIndex((s) => s.sources.includes(message))).click();
  await expect(page.locator(".timeline [data-linked]")).toHaveCount(1);
  await expect(page.locator(".timeline [data-linked]")).toContainText("Moved to");
});

test("on a phone the source opens over the note and can be closed", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`/${plain.id}/`);
  await sentence(page, 0).click();
  await expect(side(page).locator(".source").first()).toBeInViewport();
  await page.getByRole("button", { name: "Close" }).click();
  await expect(side(page).locator(".source")).toHaveCount(0);
});

test("letters do nothing outside the note", async ({ page }) => {
  await page.goto(`/${plain.id}/`);
  await page.locator(".timeline button").first().focus();
  await page.keyboard.press("a");
  await page.keyboard.press("x");
  await expect(page.getByText(/^0 of \d+ reviewed$/)).toBeVisible();
});

test("disagreements between HL7 and FHIR are marked in the note and listed with both values", async ({ page }) => {
  await page.goto(`/${flagged.id}/`);
  const i = flagged.notes.discharge.findIndex((s) => s.disagreements.length > 0);
  const d = flagged.differences[flagged.notes.discharge[i]!.disagreements[0]!]!;
  await expect(sentence(page, i)).toContainText("Sources disagree");
  const card = side(page).locator(".difference", { hasText: d.label });
  await expect(card).toContainText(`HL7: ${d.hl7}`);
  await expect(card).toContainText(`FHIR: ${d.fhir}`);
  await sentence(page, i).click();
  await expect(card).toHaveAttribute("data-linked", "true");
});

test("decisions survive switching patients, and switching works from the list", async ({ page }) => {
  await page.goto("/");
  await expect(page.locator(".patients li")).toHaveCount(40);
  await page.locator(`a[href="/${plain.id}/"]`).click();
  await sentence(page, 0).click();
  await page.keyboard.press("a");
  await page.getByLabel("Sample patient").selectOption(flagged.id);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(flagged.name);
  await expect(page.getByText(/^0 of/)).toBeVisible();
  await page.getByLabel("Sample patient").selectOption(plain.id);
  await expect(page.getByText(/^1 of/)).toBeVisible();
});

test("the progress note states its cut-off time and has its own sentences", async ({ page }) => {
  await page.goto(`/${plain.id}/`);
  await page.getByRole("tab", { name: titles.discharge }).focus();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByRole("tab", { name: titles.progress })).toBeFocused();
  await expect(page.locator(".notice")).toContainText(`recorded by ${plain.progressAsOf}`);
  await expect(page.locator(".sentence")).toHaveCount(plain.notes.progress.length);
});

test("the screen is honest about what it is", async ({ page }) => {
  await page.goto(`/${plain.id}/`);
  await expect(page.locator(".notice")).toContainText("Placeholder draft made from fixed templates");
  await expect(side(page)).toContainText("Fixed rules, not a complete check");
  await expect(page.locator("footer")).toHaveText("Independent portfolio project by Akila Lourdes Miriyala Francis. " +
    "Sample data only. Not affiliated with any company.");
  expect((await page.content()).toLowerCase()).not.toMatch(/synthetic|synthea/);
});

test("documentation gaps sit beside the note, with a question that can be copied or dismissed", async ({ page, context }) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  const a = pick((x) => x.gaps.length > 1 && x.notes.discharge.some((s) => s.gaps.includes(0)));
  const g = a.gaps[0]!;
  await page.goto(`/${a.id}/`);
  await expect(page.locator(".gap")).toHaveCount(a.gaps.length);
  const card = page.locator(".gap", { hasText: g.title });
  await expect(card.locator(".ask")).toHaveText(g.question!);
  await sentence(page, a.notes.discharge.findIndex((s) => s.gaps.includes(0))).click();
  await expect(card).toHaveAttribute("data-linked", "true");
  await expect(page.locator(".sentence", { hasText: "Documentation gap" }).first()).toBeVisible();
  await card.getByRole("button", { name: g.title }).click();
  await expect(side(page).locator(".source")).toHaveCount(g.sources.length);
  await card.getByRole("button", { name: "Copy question" }).click();
  await expect(card.getByRole("status")).toHaveText("Copied");
  const text = await page.evaluate(() => navigator.clipboard.readText());
  expect(text).toContain(g.question!);
  for (const e of g.evidence) expect(text).toContain(e.text);
  await card.getByRole("button", { name: "Dismiss" }).click();
  await expect(card.locator(".ask")).toHaveCount(0);
  await expect(card.getByRole("button", { name: "Show again" })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(card.locator(".ask")).toBeVisible();
});

test("a patient with no gaps says so", async ({ page }) => {
  await page.goto(`/${pick((x) => x.gaps.length === 0).id}/`);
  await expect(side(page)).toContainText("No gaps found by these checks.");
});

for (const colorScheme of ["light", "dark"] as const) {
  for (const width of [1440, 390]) {
    test(`no accessibility violations, ${colorScheme}, ${width} wide`, async ({ page }) => {
      await page.emulateMedia({ colorScheme });
      await page.setViewportSize({ width, height: 900 });
      await page.goto("/");
      expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
      await page.goto(`/${flagged.id}/`);
      await sentence(page, 0).click();
      await page.keyboard.press("a");
      await page.keyboard.press("x");
      await page.keyboard.press("e");
      await side(page).getByText("Original record").first().click();
      expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    });
  }
}
