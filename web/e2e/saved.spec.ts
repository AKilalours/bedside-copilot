import { readFileSync } from "node:fs";
import AxeBuilder from "@axe-core/playwright";
import { type Browser, expect, type Page, test } from "@playwright/test";
import type { Admission, Listed } from "../lib";

const load = <T,>(name: string): T => JSON.parse(readFileSync(`data/${name}.json`, "utf8"));
const all = load<Listed[]>("index").map((x) => load<Admission>(x.id));
// The tests share one database, so each uses its own patient.
const withGap = all.filter((a) => a.gaps.length > 0);
const sentence = (page: Page, i: number) => page.locator(".sentence").nth(i);
const saved = (page: Page) => expect(page.getByText("All changes saved")).toBeVisible();

async function signIn(page: Page, who = "dana") {
  await page.goto("/");
  await expect(page).toHaveURL(/sign-in/);
  await page.getByLabel("Username").fill(who);
  await page.getByLabel("Password").fill("sample-pass-phrase");
  await page.keyboard.press("Enter");
  await expect(page.getByText(/Signed in as/)).toBeVisible();
}

async function open(page: Page, a: Admission) {
  await page.goto(`/${a.id}/`);
  await saved(page);
}

async function second(browser: Browser, baseURL: string | undefined) {
  const page = await (await browser.newContext({ baseURL })).newPage();
  await signIn(page, "omar");
  return page;
}

test("decisions survive a reload, and the history says who changed what", async ({ page }) => {
  const a = withGap[0]!, [first, next] = a.notes.discharge;
  await signIn(page);
  await open(page, a);
  await sentence(page, 0).click();
  await page.keyboard.press("e");
  await page.getByLabel("Edit sentence").fill("My saved line.");
  await page.keyboard.press("Enter");
  await expect(sentence(page, 1)).toBeFocused();
  await page.keyboard.press("a");
  await page.locator(".gap").first().getByRole("button", { name: "Dismiss" }).click();
  await saved(page);
  await page.reload();
  await saved(page);
  await expect(sentence(page, 0)).toContainText("My saved line.");
  await expect(sentence(page, 0)).toContainText("Edited by you");
  await expect(sentence(page, 1)).toContainText("Accepted");
  await expect(page.locator(".gap").first().getByRole("button", { name: "Show again" })).toBeVisible();
  await page.getByText("History", { exact: true }).click();
  const edit = page.locator(".history li", { hasText: "My saved line." });
  await expect(edit).toContainText("Dana Lee edited");
  await expect(edit).toContainText(first!.text);
  await expect(page.locator(".history li", { hasText: next!.text })).toContainText("accepted");
  expect(await page.evaluate(() => localStorage.length + sessionStorage.length)).toBe(0);
  expect(await page.evaluate(() => document.cookie)).toBe(""); // the session cookie is hidden from scripts
});

test("quick changes to one sentence are saved in order", async ({ page }) => {
  await signIn(page);
  await open(page, all[1]!);
  await sentence(page, 0).click();
  for (const key of ["a", "ArrowUp", "u", "x", "ArrowUp", "u", "a"]) await page.keyboard.press(key);
  await saved(page);
  await page.reload();
  await saved(page);
  await expect(sentence(page, 0)).toContainText("Accepted");
  await page.getByText("History", { exact: true }).click();
  await expect(page.locator(".history li", { hasText: all[1]!.notes.discharge[0]!.text })).toHaveCount(5);
});

test("a second reviewer cannot overwrite a change they have not seen", async ({ page, browser, baseURL }) => {
  await signIn(page);
  await open(page, all[2]!);
  const other = await second(browser, baseURL);
  await open(other, all[2]!);
  await sentence(page, 0).click();
  await page.keyboard.press("x");
  await saved(page);
  await sentence(other, 0).click();
  await other.keyboard.press("a");
  await expect(other.locator(".problem")).toHaveText(/Dana Lee changed this first/);
  await expect(sentence(other, 0)).toContainText("Removed by Dana Lee");
  await other.context().close();
});

test("a change that cannot be saved is taken back and says so", async ({ page }) => {
  await signIn(page);
  await open(page, all[3]!);
  await page.route("**/decisions/**", (r) => r.abort());
  await sentence(page, 0).click();
  await page.keyboard.press("a");
  await expect(page.locator(".problem")).toContainText("cannot be reached");
  await expect(sentence(page, 0)).not.toContainText("Accepted");
  await page.unroute("**/decisions/**");
  await page.context().clearCookies();
  await sentence(page, 0).click();
  await page.keyboard.press("a");
  await expect(page.locator(".problem")).toContainText("You are signed out");
  await expect(sentence(page, 0)).not.toContainText("Accepted");
});

test("copying a note is recorded", async ({ page, context }) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  const a = all[4]!;
  await signIn(page);
  await open(page, a);
  await sentence(page, 0).click();
  for (let i = 0; i < a.notes.discharge.length; i++) {
    await expect(sentence(page, i)).toBeFocused();
    await page.keyboard.press("a");
  }
  await page.getByRole("button", { name: "Copy reviewed note" }).click();
  await expect(page.locator(".status")).toHaveText("Reviewed note copied.");
  await page.getByText("History", { exact: true }).click();
  await expect(page.locator(".history li").first()).toContainText("Dana Lee copied note");
});

test("signing out ends access", async ({ page }) => {
  await signIn(page);
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/sign-in/);
  await page.goto(`/${all[5]!.id}/`);
  await expect(page).toHaveURL(/sign-in/);
});

for (const colorScheme of ["light", "dark"] as const) {
  test(`no accessibility violations with saving on, ${colorScheme}`, async ({ page }) => {
    await page.emulateMedia({ colorScheme });
    await page.goto("/sign-in?failed=true");
    expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
    await signIn(page);
    await open(page, all[6]!);
    await page.getByText("History", { exact: true }).click();
    await expect(page.locator(".history li").first()).toBeVisible();
    expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  });
}
