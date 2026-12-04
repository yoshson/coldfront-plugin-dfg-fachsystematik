/*
 * A jsdom page that looks enough like ColdFront's project form for
 * dfg_cascade.js to run against it: the three steps in crispy's
 * Bootstrap 5 markup (``div_id_*`` wrappers around each select), the
 * hierarchy JSON in the ``json_script`` element, and select2 on top of the
 * selects, as ColdFront's bundle initialises it.
 *
 * jQuery and select2 are evaluated inside the jsdom window rather than
 * imported into Node, so they attach to ``window.jQuery`` and
 * ``$.fn.select2`` exactly like the bundled page does.
 */

import { readFileSync } from "node:fs";
import { createRequire } from "node:module";

import { JSDOM, VirtualConsole } from "jsdom";

const require = createRequire(import.meta.url);

const read = (id) => readFileSync(require.resolve(id), "utf8");

// Keep in sync with the versions ColdFront bundles (its static/package.json).
const JQUERY_SOURCE = read("jquery/dist/jquery.js");
const SELECT2_SOURCE = read("select2/dist/js/select2.full.js");

const CASCADE_SCRIPT = readFileSync(
  new URL(
    "../../src/coldfront_plugin_dfg_fachsystematik/static/dfg_fachsystematik/dfg_cascade.js",
    import.meta.url
  ),
  "utf8"
);

/*
 * The slice of the DFG hierarchy the script reads: ``areas[].discipline`` and
 * ``subjects[<pk>].area``. Two disciplines with two and one areas, and three
 * subjects in two review boards under discipline 1.
 */
export const TREE = {
  disciplines: [{ number: "1" }, { number: "2" }],
  areas: [
    { number: "11", discipline: "1" },
    { number: "12", discipline: "1" },
    { number: "21", discipline: "2" },
  ],
  subjects: {
    101: { area: "11" },
    102: { area: "11" },
    111: { area: "12" },
    201: { area: "21" },
  },
};

// ``[value, label, selected]`` triples, rendered as the <option>s of a step.
function options(entries) {
  return entries
    .map(
      ([value, label, selected]) =>
        `<option value="${value}"${selected ? ' selected="selected"' : ""}>${label}</option>`
    )
    .join("");
}

function optgroups(groups) {
  return groups
    .map(
      ([label, subjects]) =>
        `<optgroup label="${label}">${options(subjects)}</optgroup>`
    )
    .join("");
}

function page({ selected = "", invalidSubject = false, tree = TREE } = {}) {
  const isSelected = (value) => value === selected;
  const invalid = invalidSubject ? " is-invalid" : "";

  return `<!doctype html>
<html lang="en">
<head><title>Create project</title></head>
<body>
  <form method="post">
    <div id="div_id_field_of_science" class="mb-3">
      <fieldset aria-describedby="id_field_of_science_helptext">
        <legend for="id_field_of_science" class="form-label requiredField fs-6">
          Field of Science (DFG Fachsystematik)<span class="asteriskField">*</span>
        </legend>
        <div class="mb-3">
          <label for="id_dfg_discipline" class="form-label">Scientific discipline</label>
          <select name="dfg_discipline" id="id_dfg_discipline" class="form-select"
                  data-placeholder="Select a scientific discipline">
            <option value="">---------</option>
            ${options([
              ["1", "1 Humanities and Social Sciences"],
              ["2", "2 Life Sciences"],
            ])}
          </select>
        </div>
        <div class="mb-3">
          <label for="id_dfg_area" class="form-label">Subject area</label>
          <select name="dfg_area" id="id_dfg_area" class="form-select"
                  data-placeholder="Select a subject area">
            <option value="">---------</option>
            ${options([
              ["11", "11 Humanities"],
              ["12", "12 Social Sciences"],
              ["21", "21 Biology"],
            ])}
          </select>
        </div>
        <div class="mb-3">
          <label for="id_field_of_science" class="form-label">Subject</label>
          <select name="field_of_science" id="id_field_of_science"
                  class="form-select${invalid}">
        <option value=""></option>
        ${optgroups([
          [
            "111 Ancient Cultures",
            [
              ["101", "101 Prehistory", isSelected("101")],
              ["102", "102 Classical Archaeology", isSelected("102")],
            ],
          ],
          [
            "112 Non-European Cultures",
            [["111", "111 Ethnology", isSelected("111")]],
          ],
          ["201 Biology", [["201", "201 Zoology", isSelected("201")]]],
        ])}
          </select>
        </div>
      </fieldset>
      <script id="dfg-fachsystematik-tree" type="application/json">${
        typeof tree === "string" ? tree : JSON.stringify(tree)
      }</script>
    </div>
  </form>
</body>
</html>`;
}

function whenLoaded(window) {
  if (window.document.readyState === "complete") {
    return Promise.resolve();
  }
  return new Promise((resolve) => {
    window.addEventListener("load", resolve, { once: true });
  });
}

// Errors thrown inside the page (a listener, a DOM callback) never fail a test
// on their own: jsdom reports them to the virtual console and carries on. They
// are collected here so a test can assert the run stayed clean.
const pageErrors = [];

/** The page errors collected since the last call, clearing the list. */
export function takePageErrors() {
  return pageErrors.splice(0, pageErrors.length);
}

/**
 * Render the form and run the cascade script on it.
 *
 * @param {object} [options]
 * @param {string} [options.selected] subject pk the server rendered as selected
 * @param {boolean} [options.invalidSubject] render the server-side error class
 * @param {object|string|null} [options.tree] hierarchy payload; pass a string
 *   to put it into the page verbatim (e.g. malformed JSON), or null to omit
 *   the element entirely
 * @param {boolean} [options.select2] put select2 on the page (default true)
 * @param {boolean} [options.jquery] load jQuery at all (default true)
 * @returns {Promise<object>} the window, jQuery and the four elements
 */
export async function renderCascade({
  selected = "",
  invalidSubject = false,
  tree = TREE,
  select2 = true,
  jquery = true,
} = {}) {
  const markup = page({ selected, invalidSubject, tree });
  const virtualConsole = new VirtualConsole();
  virtualConsole.on("jsdomError", (error) => pageErrors.push(error));
  const dom = new JSDOM(
    tree === null
      ? markup.replace(/<script id="dfg-fachsystematik-tree".*?<\/script>/s, "")
      : markup,
    {
      runScripts: "outside-only",
      pretendToBeVisual: true,
      url: "https://coldfront.example.com/project/create/",
      virtualConsole,
    }
  );
  const { window } = dom;
  const document = window.document;

  if (jquery) {
    window.eval(JQUERY_SOURCE);
    if (select2) {
      window.eval(SELECT2_SOURCE);
    }
  }
  window.eval(CASCADE_SCRIPT);
  await whenLoaded(window);

  return {
    window,
    document,
    $: window.jQuery,
    tree: document.getElementById("dfg-fachsystematik-tree"),
    discipline: document.getElementById("id_dfg_discipline"),
    area: document.getElementById("id_dfg_area"),
    subject: document.getElementById("id_field_of_science"),
    // The three boxes are one field: crispy wraps them in a single fieldset.
    fieldset: document.querySelector("fieldset"),
    subjectStep: document.getElementById("div_id_field_of_science"),
  };
}

/**
 * Choose a value the way select2 does for the user: set the underlying select
 * and trigger a jQuery ``change``.
 */
export function pick(page, select, value) {
  page.$(select).val(value).trigger("change");
}

/** The option values of a step, including the empty placeholder. */
export function values(select) {
  return Array.from(select.options, (option) => option.value);
}

/** The labels of the review-board optgroups a step currently offers. */
export function groups(select) {
  return Array.from(select.children)
    .filter((node) => node.tagName === "OPTGROUP")
    .map((node) => node.label);
}
