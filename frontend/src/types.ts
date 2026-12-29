export type ViewName = "operator" | "display" | "remote" | "pairing";
export type WsRole = "operator" | "display" | "remote";
export type DisplayState = "active" | "blank" | "logo" | "pairing";

export interface SongLine {
  id?: string;
  line_order?: number;
  text_tamil?: string;
  text_tanglish?: string;
  text_english?: string;
}

export interface SongSection {
  id: string;
  label: string;
  section_type: string;
  lines: SongLine[];
}

export interface ActiveSongSnapshot {
  id: string;
  title: string;
  language: string;
  section_id: string;
  section_label: string;
  section_type: string;
  line_index: number;
  lines: SongLine[];
  sections: SongSection[];
}

export interface ActiveBibleSnapshot {
  id?: string;
  book_number: number;
  book_name: string;
  chapter: number;
  verse: number;
  translation_code: string;
  text: string;
  companion_text?: string;
  companion_translation_code?: string;
}

export interface PairingInfo {
  lan_ip: string;
  port: number;
  session_code: string;
  remote_url: string;
}

export interface SessionSnapshot {
  type?: string;
  revision: number;
  mode: "song" | "bible" | "standby";
  control_level: "auto" | "semi_auto" | "manual";
  display_state: DisplayState;
  display_lang: string;
  display_font: string;
  display_font_scale: number;
  display_bg: string;
  display_logo: string;
  display_bg_mode: "normal" | "random" | "blank";
  display_bg_speed: number;
  display_dimmer: number;
  display_safe_margin: number;
  display_text_color_override: string;
  lines_per_slide: number;
  listening: boolean;
  pairing?: PairingInfo;
  active_song: ActiveSongSnapshot | null;
  active_bible: ActiveBibleSnapshot | null;
}

export function extractLineText(line: SongLine | undefined): string {
  if (!line) return "";
  return (line.text_tamil || line.text_english || line.text_tanglish || "").trim();
}
