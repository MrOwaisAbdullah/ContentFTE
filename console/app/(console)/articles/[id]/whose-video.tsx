"use client";
/* Whose video, and its address. Someone else's needs the address: asking for it here keeps the browser from sending the
   form without it, which would lose the pasted transcript on the way back with an error. */
import { useState } from "react";

export function WhoseVideo({ field }: { field: string }) {
  const [theirs, setTheirs] = useState(false);
  return (
    <>
      <fieldset className="text-sm text-ink">
        <legend>Whose video is it?</legend>
        <label className="touch-h mt-1 flex items-center gap-2">
          <input type="radio" name="owner" value="own" required onChange={() => setTheirs(false)} className="h-4 w-4 accent-accent" />
          Mine: it counts as my own experience
        </label>
        <label className="touch-h flex items-center gap-2">
          <input type="radio" name="owner" value="third_party" required onChange={() => setTheirs(true)} className="h-4 w-4 accent-accent" />
          Someone else&apos;s: ideas and short linked quotes only
        </label>
      </fieldset>
      <label className="block text-sm text-ink">
        Address of the video (needed for someone else&apos;s)
        <input name="url" type="url" required={theirs} maxLength={500} placeholder="https://www.youtube.com/watch?v=…" className={field} />
      </label>
    </>
  );
}
