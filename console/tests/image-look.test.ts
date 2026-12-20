import assert from "node:assert/strict";
import test from "node:test";
import { imageLookSettings, normalizeHex } from "@/lib/image-look";

const form = (o: Record<string, string>) => {
  const fd = new FormData();
  for (const [k, v] of Object.entries(o)) fd.set(k, v);
  return fd;
};

test("normalizeHex accepts 6-digit hex with or without #, rejects the rest", () => {
  assert.equal(normalizeHex("0b1f3a"), "#0B1F3A");
  assert.equal(normalizeHex(" #7c3aed "), "#7C3AED");
  assert.equal(normalizeHex("#fff"), null);
  assert.equal(normalizeHex("red"), null);
});

test("imageLookSettings: absent fields keep, blank removes, invalid values are dropped", () => {
  const s = imageLookSettings(
    form({ background: "gradient", image_size: "", look_base_color: "0b1f3a", look_accent_color: "nope", look_notes: "", text_overlay: "title", overlay_position: "diagonal" }),
  );
  assert.equal(s.background, "gradient");
  assert.equal(s.image_size, null, "blank size = engine default");
  assert.equal(s.look_base_color, "#0B1F3A");
  assert.equal(s.look_accent_color, null, "an invalid colour is removed, not stored");
  assert.equal(s.look_notes, null);
  assert.equal(s.text_overlay, "title");
  assert.equal(s.overlay_position, undefined, "an unknown choice is ignored");
  assert.equal(s.look_style, undefined, "a field not on the form is left alone");
  assert.equal(s.overlay_scrim, undefined);
});

test("imageLookSettings: the fade switch stores off, or a colour", () => {
  assert.equal(imageLookSettings(form({ overlay_scrim_on: "", overlay_scrim: "#111111" })).overlay_scrim, "off");
  assert.equal(imageLookSettings(form({ overlay_scrim_on: "1", overlay_scrim: "#111111" })).overlay_scrim, "#111111");
  assert.equal(imageLookSettings(form({ overlay_scrim_on: "1", overlay_scrim: "" })).overlay_scrim, null);
});

test("imageLookSettings: text colour mode and text source", () => {
  const s = imageLookSettings(form({ overlay_text_color: "black", overlay_text_source: "title" }));
  assert.equal(s.overlay_text_color, "black");
  assert.equal(s.overlay_text_source, "title");
  assert.equal(imageLookSettings(form({ overlay_text_color: "rainbow" })).overlay_text_color, undefined);
});
