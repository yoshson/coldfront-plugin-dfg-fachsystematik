/*
 * Three-step DFG Fachsystematik selection.
 *
 * Steps 1 (scientific discipline) and 2 (subject area) are filters that narrow
 * and reveal the next step; step 3 is ColdFront's real field-of-science
 * <select>, whose options are rebuilt for the chosen subject area and stay
 * grouped by review board (Fachkollegium).
 *
 * This is progressive enhancement only: the server renders all three controls
 * fully populated, so without JavaScript the flat, searchable subject dropdown
 * keeps working. Everything the script needs is imported from the
 * server-rendered markup and the embedded hierarchy JSON — no AJAX endpoints.
 */
(function () {
  "use strict";

  var TREE_ID = "dfg-fachsystematik-tree";
  var DISCIPLINE_ID = "id_dfg_discipline";
  var AREA_ID = "id_dfg_area";
  var SUBJECT_ID = "id_field_of_science";

  function whenReady(handler) {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", handler);
    } else {
      handler();
    }
  }

  /* ---------------------------------------------------------------- helpers */

  function option(value, label) {
    var element = document.createElement("option");
    element.value = value;
    element.textContent = label;
    return element;
  }

  function clear(select) {
    while (select.firstChild) {
      select.removeChild(select.firstChild);
    }
  }

  // The element crispy and the Django admin wrap a field in; hidden as a whole
  // so label, select and help text disappear together.
  function wrapperFor(select) {
    return (
      document.getElementById("div_" + select.id) ||
      select.closest(".mb-3, .form-group, .form-row") ||
      select.parentElement
    );
  }

  function areaOf(tree, fieldOfSciencePk) {
    var subject = tree.subjects[String(fieldOfSciencePk)];
    return subject ? subject.area : "";
  }

  function disciplineOfArea(tree, areaNumber) {
    for (var i = 0; i < tree.areas.length; i++) {
      if (tree.areas[i].number === areaNumber) {
        return tree.areas[i].discipline;
      }
    }
    return "";
  }

  /* ---------------------------------------------------------------- cascade */

  whenReady(function () {
    var $ = window.jQuery;
    if (!$ || !$.fn || !$.fn.select2) {
      return; // no select2 on the page: leave the plain selects alone
    }

    var treeNode = document.getElementById(TREE_ID);
    var discipline = document.getElementById(DISCIPLINE_ID);
    var area = document.getElementById(AREA_ID);
    var subject = document.getElementById(SUBJECT_ID);
    if (!treeNode || !discipline || !area || !subject) {
      return; // not the cascade form (e.g. the Django admin)
    }

    var tree;
    try {
      tree = JSON.parse(treeNode.textContent);
    } catch (error) {
      return; // malformed payload: keep the server-rendered fallback
    }

    var areaWrapper = wrapperFor(area);
    var subjectWrapper = wrapperFor(subject);

    // Snapshot what the server rendered, so filtering never needs a round trip.
    var areaOptions = Array.prototype.map.call(area.options, function (element) {
      return {
        value: element.value,
        label: element.textContent,
        discipline: element.value ? disciplineOfArea(tree, element.value) : ""
      };
    });

    var subjectGroups = [];
    Array.prototype.forEach.call(subject.children, function (node) {
      if (node.tagName !== "OPTGROUP") {
        return;
      }
      var group = {label: node.label, options: []};
      Array.prototype.forEach.call(node.children, function (element) {
        group.options.push({
          value: element.value,
          label: element.textContent,
          area: areaOf(tree, element.value)
        });
      });
      subjectGroups.push(group);
    });

    function initSelect2(select, extra) {
      var options = {
        placeholder: select.getAttribute("data-placeholder") || "",
        allowClear: false
      };
      Object.keys(extra || {}).forEach(function (key) {
        options[key] = extra[key];
      });
      $(select).select2(options);
    }

    // select2 caches its option list, so a rebuilt <select> has to be
    // re-initialised. destroy() is a no-op on an element that was not
    // initialised yet and leaves the element's value untouched.
    function refresh(select, extra) {
      if ($(select).data("select2")) {
        $(select).select2("destroy");
      }
      initSelect2(select, extra);
    }

    function rebuildAreas(disciplineNumber) {
      clear(area);
      areaOptions.forEach(function (entry) {
        if (entry.value && entry.discipline !== disciplineNumber) {
          return;
        }
        area.appendChild(option(entry.value, entry.label));
      });
    }

    function rebuildSubjects(areaNumber) {
      clear(subject);
      subject.appendChild(option("", ""));
      if (!areaNumber) {
        return;
      }
      subjectGroups.forEach(function (group) {
        var matching = group.options.filter(function (entry) {
          return entry.area === areaNumber;
        });
        if (!matching.length) {
          return;
        }
        var optgroup = document.createElement("optgroup");
        optgroup.label = group.label;
        matching.forEach(function (entry) {
          optgroup.appendChild(option(entry.value, entry.label));
        });
        subject.appendChild(optgroup);
      });
    }

    function showSteps() {
      areaWrapper.hidden = !discipline.value;
      subjectWrapper.hidden = !(discipline.value && area.value);
      // A hidden select must not block submission with a browser validation
      // message that cannot be focused; the server-side "required" error then
      // brings the whole cascade back (see below).
      subject.disabled = subjectWrapper.hidden;
    }

    // Bound with jQuery, not addEventListener: select2 emits the change with
    // jQuery's trigger(), which runs jQuery handlers and the inline on* DOM
    // property but never addEventListener listeners. A native listener would
    // therefore never fire once select2 sits on top of the select, and the
    // second and third steps would never appear.
    $(discipline).on("change", function () {
      rebuildAreas(discipline.value);
      rebuildSubjects("");
      showSteps();
      // select2 caches the option list and measures the element it is
      // initialised on, so a rebuilt step is only re-initialised once it is
      // visible and enabled again.
      if (!areaWrapper.hidden) {
        refresh(area, {minimumResultsForSearch: Infinity});
      }
      if (!subjectWrapper.hidden) {
        refresh(subject, {});
      }
    });

    $(area).on("change", function () {
      rebuildSubjects(area.value);
      showSteps();
      refresh(subject, {});
    });

    // The server rejected the submitted subject: show every step unfiltered so
    // the error message is visible and any subject can be picked. The steps
    // keep working as filters from there on.
    if (subject.classList.contains("is-invalid")) {
      initSelect2(discipline, {minimumResultsForSearch: Infinity});
      initSelect2(area, {minimumResultsForSearch: Infinity});
      initSelect2(subject, {});
      return;
    }

    // Restore the state of an existing project: the selected subject implies
    // its subject area, which in turn implies its scientific discipline.
    var selectedSubject = subject.value;
    var selectedArea = areaOf(tree, selectedSubject);
    discipline.value = selectedArea ? disciplineOfArea(tree, selectedArea) : "";
    rebuildAreas(discipline.value);
    area.value = selectedArea;
    rebuildSubjects(selectedArea);
    subject.value = selectedSubject;
    showSteps();

    // Initialise select2 only on the steps that are now visible, so it can
    // measure them; a step revealed later is initialised by its handler.
    if (!areaWrapper.hidden) {
      refresh(area, {minimumResultsForSearch: Infinity});
    }
    if (!subjectWrapper.hidden) {
      refresh(subject, {});
    }
    initSelect2(discipline, {minimumResultsForSearch: Infinity});
  });
})();
