// What a log entry means, in words. The raw name and its data stay one click away on the Logs page.

const WORDS: Record<string, string> = {
  "article.submit": "New article added",
  "article.generate": "Article written",
  "article.edit": "Text edited",
  "article.meta_edit": "Search details changed",
  "article.brief_edit": "Brief changed",
  "article.images": "Pictures made",
  "article.gate_blocked": "Approval held back by the quality check",
  "article.run_failed": "Writing failed",
  "article.approve": "Article approved",
  "article.needs_review": "Sent back for changes",
  "article.publish": "Article published",
  "article.refresh": "Live post updated",
  "article.delivery": "Post status checked in WordPress",
  "platform.settings": "Shared settings changed",
  "usage.model": "AI request",
  "usage.image": "Picture request",
  "stage.run": "Automatic run",
  "key.create": "API key created",
  "key.revoke": "API key removed",
  "site.provision": "Site added",
  "site.deleted": "Site deleted",
  "engine.create": "Engine created",
  "engine.update": "Engine changed",
  "engine.delete": "Engine deleted",
};

export function logWords(action: string): string {
  const raw = String(action ?? "");
  if (WORDS[raw]) return WORDS[raw];
  const plain = raw.replace(/[._]+/g, " ").trim();
  return plain ? plain.charAt(0).toUpperCase() + plain.slice(1) : "";
}
