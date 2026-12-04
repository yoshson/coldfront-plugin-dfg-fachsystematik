/*
 * DFG Fachsystematik selection: three dropdowns, all visible at once.
 *
 * Step 1 (scientific discipline), step 2 (subject area) and step 3 (the
 * subject, ColdFront's real field-of-science <select> grouped by review board)
 * are always rendered, always enabled and never revealed — they only change
 * each other's *options*:
 *
 * - the chosen discipline limits the areas and the subjects,
 * - the chosen area limits the subjects,
 * - a choice further down back-fills the boxes above it, because the hierarchy
 *   is a tree: a subject implies its area, an area implies its discipline,
 * - clearing the discipline ends the filtering: the boxes below it start
 *   over, so no combination of the three can contradict itself.
 *
 * The discipline box is the way out of a narrowing: nothing narrows it, so a
 * different discipline can always be picked there and the areas of another
 * discipline stay reachable through it.
 *
 * This is progressive enhancement only: the server renders all three controls
 * fully populated, which is exactly the nothing-selected state. Without
 * JavaScript the subject dropdown keeps working as the flat, searchable list
 * it always was. Everything the script needs is imported from the
 * server-rendered markup and the embedded hierarchy JSON — no AJAX endpoints.
 *
 * Each cascade instance announces itself on its subject select: the
 * data-dfg-discipline/-area/-tree attributes point at the two filter boxes and
 * the hierarchy payload, whose ids are derived from the subject select's own
 * id. Prefixed forms therefore get their own cascade, and two of them can
 * share a page. The script tag may equally be on the page more than once (one
 * per rendered widget), so an already-bound subject is skipped.
 */
(function () {
  "use strict";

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

  // The options of a <select> (its own <option>s only) or of an <optgroup>.
  function optionsOf(node) {
    return Array.prototype.filter
      .call(node.children, function (element) {
        return element.tagName === "OPTION";
      })
      .map(function (element) {
        return {value: element.value, label: element.textContent};
      });
  }

  function groupsOf(select) {
    return Array.prototype.filter
      .call(select.children, function (node) {
        return node.tagName === "OPTGROUP";
      })
      .map(function (node) {
        return {label: node.label, options: optionsOf(node)};
      });
  }

  function hasOption(select, value) {
    return Array.prototype.some.call(select.options, function (element) {
      return element.value === value;
    });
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

  function startCascade($, subject) {
    var discipline = document.getElementById(
      subject.getAttribute("data-dfg-discipline")
    );
    var area = document.getElementById(subject.getAttribute("data-dfg-area"));
    var treeNode = document.getElementById(subject.getAttribute("data-dfg-tree"));
    if (!discipline || !area || !treeNode) {
      return; // incomplete markup: keep the server-rendered fallback
    }

    var tree;
    try {
      tree = JSON.parse(treeNode.textContent);
    } catch (error) {
      return; // malformed payload: keep the server-rendered fallback
    }
    if (!tree || !tree.areas || !tree.subjects) {
      return; // well-formed, but not a hierarchy: same fallback
    }

    // Snapshot what the server rendered, so narrowing never needs a round trip.
    // The discipline list is complete on the server and is never rebuilt: it is
    // the coarsest box, so nothing narrows it.
    var areaOptions = optionsOf(area).map(function (entry) {
      return {
        value: entry.value,
        label: entry.label,
        discipline: entry.value ? disciplineOfArea(tree, entry.value) : ""
      };
    });

    var subjectGroups = groupsOf(subject).map(function (group) {
      return {
        label: group.label,
        options: group.options.map(function (entry) {
          var areaNumber = areaOf(tree, entry.value);
          return {
            value: entry.value,
            label: entry.label,
            area: areaNumber,
            discipline: areaNumber ? disciplineOfArea(tree, areaNumber) : ""
          };
        })
      };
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

    // select2 queries the <option>s every time its dropdown opens and watches
    // the element for added/removed children, so a narrowed list needs no
    // re-initialisation — which also keeps the search input of the box the
    // user is working in. Only a value the script sets itself has to be pushed
    // into select2's rendering, and the namespaced event reaches select2 alone,
    // not the change handlers below.
    function resync(select) {
      $(select).trigger("change.select2");
    }

    // Clearing a <select> selects its first option, so the current value is
    // captured and restored when the narrowed list still offers it.
    function rebuildAreas() {
      var selected = area.value;
      clear(area);
      areaOptions.forEach(function (entry) {
        if (entry.value && discipline.value && entry.discipline !== discipline.value) {
          return;
        }
        area.appendChild(option(entry.value, entry.label));
      });
      area.value = hasOption(area, selected) ? selected : "";
    }

    function rebuildSubjects() {
      var selected = subject.value;
      clear(subject);
      subject.appendChild(option("", ""));
      subjectGroups.forEach(function (group) {
        var matching = group.options.filter(function (entry) {
          if (area.value) {
            return entry.area === area.value;
          }
          return !discipline.value || entry.discipline === discipline.value;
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
      subject.value = hasOption(subject, selected) ? selected : "";
    }

    // A finer selection answers for the boxes above it, because the hierarchy
    // is a tree: a subject implies its area, an area implies its discipline.
    // The box the user just changed is authoritative and is never back-filled.
    function backfillAreaFromSubject() {
      var areaNumber = areaOf(tree, subject.value);
      if (areaNumber) {
        area.value = areaNumber;
      }
    }

    function backfillDisciplineFromArea() {
      var disciplineNumber = disciplineOfArea(tree, area.value);
      if (disciplineNumber) {
        discipline.value = disciplineNumber;
      }
    }

    // What each box showed when the option lists were last built — the values
    // select2 has already rendered. select2 sets a box's value before it
    // triggers "change", so the handlers cannot compare against the DOM state
    // they were entered with: they compare against this.
    var rendered;

    // Bring the option lists in line with the current values, rebuilding only
    // what actually changed. ``source`` is the box the user just changed.
    function refresh(source) {
      var areasChanged = discipline.value !== rendered.discipline;
      if (areasChanged) {
        rebuildAreas(); // may clear an area the discipline no longer offers
      }
      if (areasChanged || area.value !== rendered.area) {
        rebuildSubjects();
      }

      // Values the script set itself — back-fills, list rebuilds dropping a
      // no-longer-offered value — must be pushed into select2's rendering.
      // The box the user changed has already rendered its own new value, and
      // an unchanged box has nothing to re-render.
      if (discipline !== source && discipline.value !== rendered.discipline) {
        resync(discipline);
      }
      if (area !== source && area.value !== rendered.area) {
        resync(area);
      }
      if (subject !== source && subject.value !== rendered.subject) {
        resync(subject);
      }

      rendered = {
        discipline: discipline.value,
        area: area.value,
        subject: subject.value
      };
    }

    // Restore the state of an existing project: its subject implies an area,
    // which implies a discipline, and the lists narrow around that — before
    // select2 initialises, so select2 starts from the consistent state and
    // nothing needs re-rendering. A rejected subject needs no case of its
    // own: it is not among the choices, so the re-render shows nothing
    // selected, the restore leaves every box unfiltered, and the error
    // message stays visible with any subject pickable.
    backfillAreaFromSubject();
    backfillDisciplineFromArea();
    rebuildAreas();
    rebuildSubjects();

    initSelect2(discipline, {minimumResultsForSearch: Infinity});
    initSelect2(area, {minimumResultsForSearch: Infinity});
    initSelect2(subject, {});

    rendered = {
      discipline: discipline.value,
      area: area.value,
      subject: subject.value
    };

    // Bound with jQuery, not addEventListener: select2 emits the change with
    // jQuery's trigger(), which runs jQuery handlers and the inline on* DOM
    // property but never addEventListener listeners. A native listener would
    // therefore never fire once select2 sits on top of the select.
    $(discipline).on("change", function () {
      // Clearing the coarsest box ends the filtering: the boxes below it
      // start over, so no combination of the three can contradict itself.
      // (Changing it has the same effect through the rebuilds, which drop
      // whatever the new discipline does not offer.)
      if (!discipline.value) {
        area.value = "";
        subject.value = "";
      }
      refresh(discipline);
    });

    $(area).on("change", function () {
      backfillDisciplineFromArea();
      refresh(area);
    });

    $(subject).on("change", function () {
      backfillAreaFromSubject();
      backfillDisciplineFromArea();
      refresh(subject);
    });
  }

  whenReady(function () {
    var $ = window.jQuery;
    if (!$ || !$.fn || !$.fn.select2) {
      return; // no select2 on the page: leave the plain selects alone
    }

    Array.prototype.forEach.call(
      document.querySelectorAll("select[data-dfg-tree]"),
      function (subject) {
        // The script tag is rendered once per widget, so a page may carry it
        // more than once: subjects that are already bound are skipped.
        if (!$.data(subject, "dfg-cascade")) {
          $.data(subject, "dfg-cascade", true);
          startCascade($, subject);
        }
      }
    );
  });
})();
