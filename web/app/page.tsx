import Link from "next/link";
import { Mode } from "@/components/decisions";
import { hospital, list } from "./data";

export default function Home() {
  return (
    <main className="home">
      <h1>Bedside Copilot</h1>
      <p>{hospital().name}</p>
      <Mode />
      <p>Choose a sample patient to review a draft note. Every sentence shows where it came from.</p>
      <ul className="patients">
        {list().map((a) => (
          <li key={a.id}>
            <Link href={`/${a.id}/`} prefetch={false}>
              <strong>{a.name}</strong>
              <span>{a.age}, {a.sex}</span>
              <span>{a.reason}</span>
              <span className="when">Admitted {a.admitted}</span>
            </Link>
          </li>
        ))}
      </ul>
    </main>
  );
}
