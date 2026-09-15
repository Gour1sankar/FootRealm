// football-data.org (the ingestion provider — CLAUDE.md §6/§9) returns each
// competition's official registry name, which isn't always the name fans
// actually use (e.g. Spain's top flight is officially "Primera Division"
// but everyone calls it "La Liga"). This is a display-only remap — the
// stored/matched value from the API is untouched.
const COMPETITION_DISPLAY_NAMES: Record<string, string> = {
  "Primera Division": "La Liga",
  "Campeonato Brasileiro Série A": "Brasileirão",
  "Primeira Liga": "Liga Portugal",
  "Championship": "EFL Championship",
};

export function competitionDisplayName(name: string): string {
  return COMPETITION_DISPLAY_NAMES[name] ?? name;
}
