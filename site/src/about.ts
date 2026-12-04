// The about panel (SPEC section 8.6): sources with links and licences,
// retrieval dates from the manifest, the population concept, the reference
// geography and the known series breaks. The CSV button lives here too.

import type { SiteData } from "./data";
import { dateLabel, locale, t } from "./i18n";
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

export function aboutContent(data: SiteData, lang: Language): HTMLElement[] {
  const { manifest, population } = data;
  const reference = dateLabel(lang, Number(population.reference_version.slice(0, 4)));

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
    const link = element("a", name);
    link.href = download.url;
    item.append(link, ` (${t(lang, "about_retrieved", { date: day(lang, download.retrieved_at) })})`);
    files.append(item);
  }

  const breaks = element("ul");
  for (const note of population.breaks) breaks.append(element("li", note[lang]));
  for (const year of population.estimate_years) {
    breaks.append(element("li", t(lang, "about_estimate", { year })));
  }

  return [
    element("p", t(lang, "about_intro", { reference })),
    section(t(lang, "about_concept"), element("p", t(lang, "about_concept_value"))),
    section(t(lang, "about_reference"), element("p", t(lang, "about_reference_value", { reference }))),
    section(t(lang, "about_breaks"), breaks),
    section(
      t(lang, "about_validation"),
      element(
        "p",
        t(lang, "about_validation_value", {
          years: manifest.validation.eurostat_years,
          updated: day(lang, manifest.validation.eurostat_updated.slice(0, 10)),
        }),
      ),
    ),
    section(t(lang, "about_sources"), sources),
    section(t(lang, "about_files"), files),
    element("p", t(lang, "about_generated", { date: day(lang, manifest.generated) })),
  ];
}
