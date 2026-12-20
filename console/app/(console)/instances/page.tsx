import { redirect } from "next/navigation";

// Engines are managed on the Engine settings page; this keeps old links working.
export default async function InstancesPage({ searchParams }: { searchParams: Promise<Record<string, string>> }) {
  const sp = await searchParams;
  const q = new URLSearchParams(sp).toString();
  redirect(q ? `/engine?${q}` : "/engine");
}
