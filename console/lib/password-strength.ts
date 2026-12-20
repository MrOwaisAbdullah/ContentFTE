// Local password strength estimate for the set/change forms (plan A3). Pure and offline:
// length plus character variety, no network and no dictionary service.

export interface PasswordStrength {
  score: 0 | 1 | 2 | 3 | 4;
  label: "Too short" | "Weak" | "Fair" | "Good" | "Strong";
  hints: string[];
}

export function passwordStrength(password: string): PasswordStrength {
  const pw = password || "";
  if (pw.length < 12) {
    const hints: string[] = [];
    if (pw.length < 12) hints.push("Use at least 12 characters");
    if (!/[A-Z]/.test(pw) || !/[a-z]/.test(pw)) hints.push("Mix upper and lower case");
    if (!/\d/.test(pw)) hints.push("Add a number");
    if (!/[^A-Za-z0-9]/.test(pw)) hints.push("Add a symbol");
    return { score: pw.length === 0 ? 0 : 1, label: pw.length === 0 ? "Too short" : "Weak", hints: hints.slice(0, 3) };
  }
  const classes =
    (/[a-z]/.test(pw) ? 1 : 0) +
    (/[A-Z]/.test(pw) ? 1 : 0) +
    (/\d/.test(pw) ? 1 : 0) +
    (/[^A-Za-z0-9]/.test(pw) ? 1 : 0);
  let score: 1 | 2 | 3 | 4 = 1;
  if (pw.length >= 12) score = 2;
  if (pw.length >= 12 && classes >= 2) score = 3;
  if (pw.length >= 16 && classes >= 3) score = 4;
  const label = (["Too short", "Weak", "Fair", "Good", "Strong"] as const)[score];
  const hints: string[] = [];
  if (classes < 2) hints.push("Mix upper and lower case");
  if (classes < 3) hints.push("Add a number");
  if (classes < 4) hints.push("Add a symbol");
  if (pw.length < 16) hints.push("Longer is stronger (16+)");
  return { score, label, hints: hints.slice(0, 3) };
}
