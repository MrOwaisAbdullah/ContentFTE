// Turns the guided questions of "New article" into the labelled brief the engine reads (lib/brief_parser.py).
export interface BriefAnswers {
  topic: string;
  keyword: string;
  reader: string;
  goal: string;
  cover: string;
  links: string;
  rules: string;
}

export const NO_ANSWERS: BriefAnswers = { topic: "", keyword: "", reader: "", goal: "", cover: "", links: "", rules: "" };

const LABELS: [keyof BriefAnswers, string][] = [
  ["topic", "Topic"],
  ["keyword", "Main keyword"],
  ["reader", "Reader"],
  ["goal", "Goal"],
  ["cover", "Cover"],
  ["links", "Internal links"],
  ["rules", "Rules"],
];

export function briefFromAnswers(answers: BriefAnswers): string {
  return LABELS.map(([key, label]) => {
    // One line per label: a line such as "Goal: save money" inside an answer must not be read as a label.
    const lines = answers[key].split("\n").map((l) => l.trim()).filter(Boolean);
    if (!lines.length) return "";
    return lines.length === 1 ? `${label}: ${lines[0]}` : `${label}: ${lines.map((l) => l.replace(/[.;,]+$/, "")).join("; ")}`;
  })
    .filter(Boolean)
    .join("\n");
}
