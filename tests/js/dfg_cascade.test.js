/*
 * Regression tests for static/dfg_fachsystematik/dfg_cascade.js, run in jsdom
 * against a page that carries select2 on the steps like ColdFront's bundle
 * does.
 *
 * The three boxes are always visible and always enabled: they narrow each
 * other's options instead of revealing each other. A choice further down
 * back-fills the boxes above it, so no combination can contradict itself.
 *
 * Why select2 matters: select2 hides the native <select> and emits the
 * "change" event with jQuery's trigger(), which only reaches jQuery handlers
 * and inline on* properties — never addEventListener() listeners. The tests
 * drive the same path: jQuery-triggered changes on the boxes.
 */

import assert from "node:assert/strict";
import { afterEach, describe, test } from "node:test";

import {
  CASCADE_SCRIPT,
  TREE,
  groups,
  pick,
  renderCascade,
  select2Text,
  takePageErrors,
  values,
} from "./harness.js";

const reviewBoards = [
  "111 Ancient Cultures",
  "112 Non-European Cultures",
  "201 Biology",
];

const subjectsOf = (area) =>
  Object.keys(TREE.subjects).filter((pk) => TREE.subjects[pk].area === area);

describe("dfg cascade script", () => {
  afterEach(() => {
    // An error thrown inside a page listener would otherwise pass silently.
    assert.deepEqual(takePageErrors(), []);
  });

  test("renders all three boxes at once, unfiltered and enabled", async () => {
    const page = await renderCascade();

    assert.ok(page.fieldset, "the three boxes are one group");
    assert.equal(page.fieldset.hidden, false);
    for (const box of [page.discipline, page.area, page.subject]) {
      assert.equal(box.hidden, false);
      assert.equal(box.disabled, false);
    }
    assert.deepEqual(values(page.area), ["", "11", "12", "21"]);
    assert.deepEqual(values(page.subject), ["", "101", "102", "111", "201"]);
    assert.deepEqual(groups(page.subject), reviewBoards);
    assert.ok(page.$(page.discipline).data("select2"), "select2 on the discipline");
    assert.ok(page.$(page.area).data("select2"), "select2 on the subject area");
    assert.ok(page.$(page.subject).data("select2"), "select2 on the subject");
  });

  test("a discipline narrows the areas and the subjects", async () => {
    const page = await renderCascade();

    pick(page, page.discipline, "1");

    assert.deepEqual(values(page.area), ["", "11", "12"]);
    assert.deepEqual(values(page.subject), ["", "101", "102", "111"]);
    assert.deepEqual(groups(page.subject), reviewBoards.slice(0, 2));
  });

  test("a subject area narrows the subjects and back-fills its discipline", async () => {
    const page = await renderCascade();

    pick(page, page.area, "21");

    assert.equal(page.discipline.value, "2");
    // The area list follows the discipline that was just back-filled.
    assert.deepEqual(values(page.area), ["", "21"]);
    assert.deepEqual(values(page.subject), ["", "201"]);
    assert.deepEqual(groups(page.subject), ["201 Biology"]);
  });

  test("a subject back-fills its area and discipline", async () => {
    const page = await renderCascade();

    pick(page, page.subject, "101");

    assert.equal(page.area.value, "11");
    assert.equal(page.discipline.value, "1");
    assert.deepEqual(values(page.area), ["", "11", "12"]);
    // The subject list now follows the area it was narrowed by.
    assert.deepEqual(values(page.subject), ["", "101", "102"]);
    assert.equal(page.subject.value, "101");
  });

  test("picking another discipline drops a subject from the old one", async () => {
    const page = await renderCascade();
    pick(page, page.discipline, "1");
    pick(page, page.area, "11");
    pick(page, page.subject, "101");

    pick(page, page.discipline, "2");

    assert.equal(page.area.value, "");
    assert.equal(page.subject.value, "");
    assert.deepEqual(values(page.area), ["", "21"]);
    assert.deepEqual(values(page.subject), ["", "201"]);
  });

  test("clearing a box widens the boxes below it again", async () => {
    const page = await renderCascade();
    pick(page, page.discipline, "1");
    pick(page, page.area, "11");
    assert.deepEqual(values(page.subject), ["", "101", "102"]);

    pick(page, page.area, "");

    assert.deepEqual(values(page.subject), ["", "101", "102", "111"]);
  });

  test("clearing the discipline clears the area and subject below it", async () => {
    const page = await renderCascade();
    pick(page, page.discipline, "1");
    pick(page, page.area, "11");
    pick(page, page.subject, "101");

    pick(page, page.discipline, "");

    // The boxes below a cleared discipline start over. Without this the area
    // kept its selection while the discipline box above it showed nothing —
    // a state the hierarchy cannot back-fill out of.
    assert.equal(page.area.value, "");
    assert.equal(page.subject.value, "");
    assert.deepEqual(values(page.area), ["", "11", "12", "21"]);
    assert.deepEqual(values(page.subject), ["", "101", "102", "111", "201"]);
  });

  test("a native change event narrows as well", async () => {
    const page = await renderCascade();

    page.discipline.value = "2";
    page.discipline.dispatchEvent(new page.window.Event("change"));

    assert.deepEqual(values(page.area), ["", "21"]);
    assert.deepEqual(values(page.subject), ["", "201"]);
  });

  test("keeps select2 on the box the user is working in", async () => {
    const page = await renderCascade();
    const instance = page.$(page.area).data("select2");

    pick(page, page.area, "21");

    // Narrowing the area list must not destroy and re-create its select2,
    // which would drop the search input and the focus.
    assert.equal(page.$(page.area).data("select2"), instance);
  });

  test("the boxes a back-fill changed show their new value in select2", async () => {
    const page = await renderCascade();

    pick(page, page.subject, "101");

    // A back-fill changes the DOM value of boxes the user did not touch;
    // select2 only re-renders those because refresh pushes them through the
    // namespaced change.select2 event. The DOM values alone prove nothing.
    assert.equal(page.area.value, "11");
    assert.equal(select2Text(page, page.area), "11 Humanities");
    assert.equal(select2Text(page, page.discipline), "1 Humanities and Social Sciences");
  });

  test("keeps working across repeated changes", async () => {
    const page = await renderCascade();

    for (const [discipline, areas] of [
      ["1", ["", "11", "12"]],
      ["2", ["", "21"]],
      ["1", ["", "11", "12"]],
    ]) {
      pick(page, page.discipline, discipline);

      assert.deepEqual(values(page.area), areas);

      pick(page, page.area, areas[1]);

      assert.deepEqual(values(page.subject), ["", ...subjectsOf(areas[1])]);
      pick(page, page.subject, subjectsOf(areas[1])[0]);
      assert.equal(page.subject.value, subjectsOf(areas[1])[0]);
      assert.ok(page.$(page.subject).data("select2"), `subject after ${discipline}`);
    }
  });

  test("restores an existing project and narrows around its subject", async () => {
    const page = await renderCascade({ selected: "101" });

    assert.equal(page.discipline.value, "1");
    assert.equal(page.area.value, "11");
    assert.equal(page.subject.value, "101");
    assert.deepEqual(values(page.area), ["", "11", "12"]);
    assert.deepEqual(values(page.subject), ["", "101", "102"]);
    assert.deepEqual(groups(page.subject), ["111 Ancient Cultures"]);
  });

  test("shows every option when the server rejected the subject", async () => {
    const page = await renderCascade({ invalidSubject: true });

    assert.equal(page.fieldset.hidden, false);
    // A rejected subject is not among the choices, so the re-render shows
    // nothing selected: the restore leaves every box unfiltered, the error
    // message stays visible and any subject can be picked.
    assert.deepEqual(values(page.area), ["", "11", "12", "21"]);
    assert.deepEqual(groups(page.subject), reviewBoards);
    assert.ok(page.$(page.discipline).data("select2"));
    assert.ok(page.$(page.area).data("select2"));
    assert.ok(page.$(page.subject).data("select2"));
  });

  test("leaves the plain selects alone when the page has no select2", async () => {
    const page = await renderCascade({ select2: false });

    assert.equal(page.subject.disabled, false);
    assert.deepEqual(values(page.area), ["", "11", "12", "21"]);
    assert.deepEqual(groups(page.subject), reviewBoards);
  });

  test("leaves the plain selects alone when jQuery is missing", async () => {
    const page = await renderCascade({ jquery: false });

    assert.deepEqual(values(page.area), ["", "11", "12", "21"]);
  });

  test("keeps the server-rendered markup when the hierarchy is malformed", async () => {
    const page = await renderCascade({ tree: "{not json" });

    assert.deepEqual(values(page.area), ["", "11", "12", "21"]);
    assert.deepEqual(groups(page.subject), reviewBoards);
  });

  test("keeps the server-rendered markup when the payload is not a hierarchy", async () => {
    const page = await renderCascade({ tree: {} });

    // Well-formed JSON with the wrong shape used to crash the script mid-way
    // and leave the boxes without select2; the guard keeps the fallback.
    assert.deepEqual(values(page.area), ["", "11", "12", "21"]);
    assert.deepEqual(groups(page.subject), reviewBoards);
    assert.ok(!page.$(page.discipline).data("select2"));
    assert.ok(!page.$(page.area).data("select2"));
    assert.deepEqual(takePageErrors(), []);
  });

  test("keeps the server-rendered markup when the hierarchy is missing", async () => {
    const page = await renderCascade({ tree: null });

    assert.equal(page.tree, null);
    assert.deepEqual(values(page.area), ["", "11", "12", "21"]);
  });

  test("two cascades on one page narrow independently", async () => {
    // The second instance has a prefixed id, as a second form would render it.
    const page = await renderCascade({
      more: [{ subjectId: "id_extra-field_of_science" }],
    });
    const [first, second] = page.instances;

    pick(page, first.discipline, "1");
    assert.deepEqual(values(first.area), ["", "11", "12"]);
    // The other instance is untouched.
    assert.deepEqual(values(second.area), ["", "11", "12", "21"]);

    pick(page, second.subject, "201");
    assert.equal(second.area.value, "21");
    assert.equal(second.discipline.value, "2");
    assert.equal(first.area.value, ""); // nothing was picked there
    assert.deepEqual(values(first.subject), ["", "101", "102", "111"]);
  });

  test("a second script tag skips instances that are already bound", async () => {
    // The script tag is rendered once per widget: a page with two cascades
    // carries it twice, so the second run must not re-initialise anything.
    const page = await renderCascade();
    const select2 = page.$(page.subject).data("select2");

    page.window.eval(CASCADE_SCRIPT);

    assert.equal(page.$(page.subject).data("select2"), select2);
    pick(page, page.discipline, "1");
    assert.deepEqual(values(page.area), ["", "11", "12"]);
    assert.deepEqual(takePageErrors(), []);
  });
});
