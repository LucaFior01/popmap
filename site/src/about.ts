// The about panel (SPEC section 8.6): sources with links and licences,
// retrieval dates from the manifest, the population concept, the reference
// geography and the known series breaks. The CSV button lives here too.

import type { SiteData } from "./data";
import { dateLabel, locale, t, type StringKey } from "./i18n";
import type { Language } from "./state";

function element<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  text?: string,
): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  return node;
}

function section(title: string, ...content: HTMLElement[]): HTMLElement {
  const part = element("section");
  part.append(element("h3", title), ...content);
  return part;
}

function day(lang: Language, iso: string): string {
  return new Date(iso).toLocaleDateString(locale(lang), { day: "numeric", month: "long", year: "numeric" });
}

/** How the scope's reference geography is named: a date for Italy, a version elsewhere. */
export function referenceLabel(data: SiteData, lang: Language): string {
  const version = data.population.reference_version;
  return data.scope === "italy" ? dateLabel(lang, Number(version.slice(0, 4))) : version;
}

export function aboutContent(data: SiteData, lang: Language): HTMLElement[] {
  const { manifest, population, scope, table } = data;
  const reference = referenceLabel(data, lang);

  const sources = element("ul");
  for (const source of manifest.sources) {
    const item = element("li");
    const link = element("a", source.name);
    link.href = source.url;
    link.rel = "noopener";
    item.append(link, element("br"), element("small", `${t(lang, "about_licence")}: ${source.licence}`));
    sources.append(item);
  }

  const files = element("ul");
  files.className = "files";
  for (const download of manifest.downloads) {
    const name = download.url.split("/").pop()?.split("?")[0] ?? download.url;
    const item = element("li");
    const link = element("a", decodeURIComponent(name));
    link.href = download.url;
    item.append(link, ` (${t(lang, "about_retrieved", { date: day(lang, download.retrieved_at) })})`);
    files.append(item);
  }

  const breaks = element("ul");
  for (const note of population.breaks) breaks.append(element("li", note[lang]));
  for (const year of table.yearsFlagged("estimate")) {
    breaks.append(element("li", t(lang, "about_estimate", { year })));
  }
  const projections = table.yearsFlagged("projection");
  if (projections.length > 0) {
    const years = `${projections[0]}–${projections[projections.length - 1]}`;
    breaks.append(element("li", t(lang, "about_projection", { year: years })));
  }

  const { validation } = manifest;
  const checks = element(
    "p",
    t(lang, `about_validation_value_${scope}` as StringKey, {
      years: validation.eurostat_years ?? "",
      updated: validation.eurostat_updated ? day(lang, validation.eurostat_updated.slice(0, 10)) : "",
    }),
  );

  const parts = [
    element("p", t(lang, `about_intro_${scope}` as StringKey, { reference })),
    section(t(lang, "about_concept"), element("p", t(lang, `about_concept_value_${scope}` as StringKey))),
    section(
      t(lang, "about_reference"),
      element("p", t(lang, `about_reference_value_${scope}` as StringKey, { reference })),
    ),
  ];
  if (breaks.childElementCount > 0) parts.push(section(t(lang, "about_breaks"), breaks));
  parts.push(section(t(lang, "about_validation"), checks));
  if (manifest.not_shown.length > 0) {
    const list = element("ul");
    for (const entry of manifest.not_shown) list.append(element("li", `${entry.name}: ${entry.reason}`));
    parts.push(section(t(lang, "about_not_shown"), list));
  }
  parts.push(
    section(t(lang, "about_sources"), sources),
    section(t(lang, "about_files"), files),
    element("p", t(lang, "about_generated", { date: day(lang, manifest.generated) })),
  );
  return parts;
}
