import type { Metadata } from "next";
import { Review } from "@/components/review";
import { admission, hospital, list } from "../data";

type Props = { params: Promise<{ id: string }> };
export const dynamicParams = false;
export const generateStaticParams = () => list().map(({ id }) => ({ id }));

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  return { title: `${admission((await params).id).name}, Bedside Copilot` };
}

export default async function Page({ params }: Props) {
  const { id } = await params;
  return <Review key={id} a={admission(id)} patients={list()} hospital={hospital()} />;
}
