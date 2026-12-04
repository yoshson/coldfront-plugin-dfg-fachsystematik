/*
 * Regression tests for static/dfg_fachsystematik/dfg_cascade.js, run in jsdom
 * against a page that carries select2 on the steps like ColdFront's bundle
 * does.
 *
 * Why select2 matters: select2 hides the native <select> and emits the
 * "change" event with jQuery's trigger(), which only reaches jQuery handlers
 * and inline on* properties — never addEventListener() listeners. Binding the
 * cascade with addEventListener therefore left steps 2 and 3 hidden forever.
 * The tests drive the same path: jQuery-triggered changes on the steps.
 */

import assert from "node:assert/strict";
import { afterEach, describe, test } from "node:test";

import {
  TREE,
  groups,
  pick,
  renderCascade,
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

  test("starts with only the discipline step showing", async () => {
    const page = await renderCascade();

    assert.ok(page.$(page.discipline).data("select2"), "select2 on step 1");
    assert.equal(page.disciplineStep.hidden, false);
    assert.equal(page.areaStep.hidden, true);
    assert.equal(page.subjectStep.hidden, true);
    assert.equal(page.subject.disabled, true);
  });

  test("a discipline picked through select2 reveals and fills the areas", async () => {
    const page = await renderCascade();

    pick(page, page.discipline, "1");

    assert.equal(page.areaStep.hidden, false);
    assert.deepEqual(values(page.area), ["", "11", "12"]);
    assert.ok(page.$(page.area).data("select2"), "select2 re-initialised on step 2");
    // The subject still waits for an area.
    assert.equal(page.subjectStep.hidden, true);
    assert.equal(page.subject.disabled, true);
  });

  test("an area picked through select2 reveals its subjects, grouped by review board", async () => {
    const page = await renderCascade();
    pick(page, page.discipline, "1");

    pick(page, page.area, "11");

    assert.equal(page.subjectStep.hidden, false);
    assert.equal(page.subject.disabled, false);
    assert.deepEqual(values(page.subject), ["", "101", "102"]);
    assert.deepEqual(groups(page.subject), ["111 Ancient Cultures"]);
    assert.ok(
      page.$(page.subject).data("select2"),
      "select2 re-initialised on step 3"
    );
  });

  test("a native change event advances the cascade as well", async () => {
    const page = await renderCascade();

    page.discipline.value = "2";
    page.discipline.dispatchEvent(new page.window.Event("change"));

    assert.equal(page.areaStep.hidden, false);
    assert.deepEqual(values(page.area), ["", "21"]);
  });

  test("switching the discipline re-filters the areas and resets the subject", async () => {
    const page = await renderCascade();
    pick(page, page.discipline, "1");
    pick(page, page.area, "11");
    pick(page, page.subject, "101");

    pick(page, page.discipline, "2");

    assert.deepEqual(values(page.area), ["", "21"]);
    assert.equal(page.area.value, "");
    assert.deepEqual(values(page.subject), [""]);
    assert.equal(page.subjectStep.hidden, true);
    assert.equal(page.subject.disabled, true);
  });

  test("keeps working across repeated discipline changes", async () => {
    const page = await renderCascade();

    for (const [discipline, areas] of [
      ["1", ["", "11", "12"]],
      ["2", ["", "21"]],
      ["1", ["", "11", "12"]],
    ]) {
      pick(page, page.discipline, discipline);

      assert.deepEqual(values(page.area), areas);
      assert.ok(page.$(page.area).data("select2"), `select2 after ${discipline}`);

      pick(page, page.area, areas[1]);

      assert.deepEqual(values(page.subject), ["", ...subjectsOf(areas[1])]);
      assert.ok(
        page.$(page.subject).data("select2"),
        `subject after ${discipline}`
      );
      pick(page, page.subject, subjectsOf(areas[1])[0]);
      assert.equal(page.subject.value, subjectsOf(areas[1])[0]);
    }
  });

  test("restores all three steps of an existing project", async () => {
    const page = await renderCascade({ selected: "101" });

    assert.equal(page.discipline.value, "1");
    assert.equal(page.area.value, "11");
    assert.equal(page.subject.value, "101");
    assert.equal(page.areaStep.hidden, false);
    assert.equal(page.subjectStep.hidden, false);
    assert.equal(page.subject.disabled, false);
    assert.deepEqual(values(page.area), ["", "11", "12"]);
    assert.ok(page.$(page.discipline).data("select2"), "select2 on step 1");
    assert.ok(page.$(page.area).data("select2"), "select2 on the area step");
    assert.ok(
      page.$(page.subject).data("select2"),
      "select2 on the subject step"
    );
  });

  test("shows every step unfiltered when the server rejected the subject", async () => {
    const page = await renderCascade({ invalidSubject: true });

    assert.equal(page.areaStep.hidden, false);
    assert.equal(page.subjectStep.hidden, false);
    assert.equal(page.subject.disabled, false);
    // Nothing is narrowed, so the subject the error message is about stays
    // selectable and the two steps keep working as filters from here on.
    assert.deepEqual(values(page.area), ["", "11", "12", "21"]);
    assert.deepEqual(groups(page.subject), reviewBoards);
    assert.ok(page.$(page.discipline).data("select2"));
    assert.ok(page.$(page.area).data("select2"));
    assert.ok(page.$(page.subject).data("select2"));
  });

  test("leaves the plain selects alone when the page has no select2", async () => {
    const page = await renderCascade({ select2: false });

    assert.equal(page.areaStep.hidden, false);
    assert.equal(page.subjectStep.hidden, false);
    assert.equal(page.subject.disabled, false);
    assert.deepEqual(values(page.area), ["", "11", "12", "21"]);
    assert.deepEqual(groups(page.subject), reviewBoards);
  });

  test("leaves the plain selects alone when jQuery is missing", async () => {
    const page = await renderCascade({ jquery: false });

    assert.equal(page.areaStep.hidden, false);
    assert.deepEqual(values(page.area), ["", "11", "12", "21"]);
  });

  test("keeps the server-rendered markup when the hierarchy is malformed", async () => {
    const page = await renderCascade({ tree: "{not json" });

    assert.equal(page.areaStep.hidden, false);
    assert.deepEqual(values(page.area), ["", "11", "12", "21"]);
    assert.deepEqual(groups(page.subject), reviewBoards);
  });

  test("keeps the server-rendered markup when the hierarchy is missing", async () => {
    const page = await renderCascade({ tree: null });

    assert.equal(page.tree, null);
    assert.equal(page.areaStep.hidden, false);
    assert.deepEqual(values(page.area), ["", "11", "12", "21"]);
  });
});
