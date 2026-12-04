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

const CASCADE_SCRIPT_PATH = new URL(
  "../../src/coldfront_plugin_dfg_fachsystematik/static/dfg_fachsystematik/dfg_cascade.js",
  import.meta.url
);

/** The cascade script, for tests that evaluate it a second time (as a page
 * with two cascade widgets would make the browser do). */
export const CASCADE_SCRIPT = readFileSync(CASCADE_SCRIPT_PATH, "utf8");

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

const reviewBoards = [
  ["111 Ancient Cultures", [["101", "101 Prehistory"], ["102", "102 Classical Archaeology"]]],
  ["112 Non-European Cultures", [["111", "111 Ethnology"]]],
  ["201 Biology", [["201", "201 Zoology"]]],
];

// ``[value, label, selected]`` triples, rendered as the <option>s of a step.
function options(entries) {
  return entries
    .map(
      ([value, label, selected]) =>
        `<option value="${value}"${selected ? ' selected="selected"' : ""}>${label}</option>`
    )
    .join("");
}

/*
 * One cascade instance, as the widget template renders it: the three steps in
 * crispy's fieldset, ids derived from the subject select's own id, the subject
 * select announcing the instance through data-dfg-* attributes, and the
 * hierarchy JSON next to it.
 */
function instance({ subjectId, tree, selected = "", invalidSubject = false } = {}) {
  const isSelected = (value) => value === selected;
  const invalid = invalidSubject ? " is-invalid" : "";
  const disciplineId = `${subjectId}_discipline`;
  const areaId = `${subjectId}_area`;
  const treeId = `${subjectId}_tree`;
  const treeJson = typeof tree === "string" ? tree : JSON.stringify(tree ?? TREE);

  return `<fieldset aria-describedby="${subjectId}_helptext">
    <div class="mb-3">
      <label for="${disciplineId}" class="form-label">Scientific discipline</label>
      <select id="${disciplineId}" class="form-select"
              data-placeholder="Select a scientific discipline">
        <option value=""></option>
        <option value="1">1 Humanities and Social Sciences</option>
        <option value="2">2 Life Sciences</option>
      </select>
    </div>
    <div class="mb-3">
      <label for="${areaId}" class="form-label">Subject area</label>
      <select id="${areaId}" class="form-select"
              data-placeholder="Select a subject area">
        <option value=""></option>
        <option value="11">11 Humanities</option>
        <option value="12">12 Social Sciences</option>
        <option value="21">21 Biology</option>
      </select>
    </div>
    <div class="mb-3">
      <label for="${subjectId}" class="form-label">Subject</label>
      <select name="field_of_science" id="${subjectId}"
              class="form-select${invalid}"
              data-dfg-discipline="${disciplineId}"
              data-dfg-area="${areaId}"
              data-dfg-tree="${treeId}"
              data-placeholder="Select a subject (Fach)">
        <option value=""></option>
        ${reviewBoards
          .map(
            ([label, subjects]) =>
              `<optgroup label="${label}">${options(
                subjects.map(([value, label]) => [value, label, isSelected(value)])
              )}</optgroup>`
          )
          .join("")}
      </select>
    </div>
    <script id="${treeId}" type="application/json">${treeJson}</script>
  </fieldset>`;
}

function page({ selected, invalidSubject, tree, more }) {
  const first = instance({ subjectId: "id_field_of_science", tree, selected, invalidSubject });
  const rest = (more ?? []).map((options_) => instance({ tree: TREE, ...options_ }));
  return `<!doctype html>
<html lang="en">
<head><title>Create project</title></head>
<body>
  <form method="post">
    <div id="div_id_field_of_science" class="mb-3">
      ${[first, ...rest].join("\n")}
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
 * @param {Array<object>} [options.more] further cascade instances to render
 *   (e.g. `{subjectId: "id_extra-field_of_science"}`); they receive the full
 *   TREE payload
 * @returns {Promise<object>} the window, jQuery, the first instance's elements
 *   and, under ``instances``, the elements of every cascade on the page
 */
export async function renderCascade({
  selected = "",
  invalidSubject = false,
  tree = TREE,
  select2 = true,
  jquery = true,
  more = [],
} = {}) {
  const markup = page({ selected, invalidSubject, tree, more });
  const virtualConsole = new VirtualConsole();
  virtualConsole.on("jsdomError", (error) => pageErrors.push(error));
  const dom = new JSDOM(
    tree === null
      ? markup.replace(/<script id="id_field_of_science_tree".*?<\/script>/s, "")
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

  const instanceHandles = (subjectId) => ({
    subject: document.getElementById(subjectId),
    discipline: document.getElementById(`${subjectId}_discipline`),
    area: document.getElementById(`${subjectId}_area`),
    tree: document.getElementById(`${subjectId}_tree`),
  });
  const first = instanceHandles("id_field_of_science");
  const instances = [
    first,
    ...more.map(({ subjectId }) => instanceHandles(subjectId)),
  ];

  return {
    window,
    document,
    $: window.jQuery,
    ...first,
    instances,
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

/** What a box's select2 shows as its current selection. */
export function select2Text(page, select) {
  return page.$(select).parent().find(".select2-selection__rendered").text();
}

/** The labels of the review-board optgroups a step currently offers. */
export function groups(select) {
  return Array.from(select.children)
    .filter((node) => node.tagName === "OPTGROUP")
    .map((node) => node.label);
}
