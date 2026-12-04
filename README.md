# coldfront-plugin-dfg-fachsystematik

A [ColdFront](https://coldfront.readthedocs.io/) plugin that lets PIs select a
**field of science for their project according to the DFG
Fachsystematik (2024–2028)** — the classification of scientific disciplines,
subject areas, review boards and subjects published by the Deutsche
Forschungsgemeinschaft (DFG, German Research Foundation).

## How it works

The plugin stores the DFG classification **inside ColdFront's native field
of science data**:

- Each of the 214 DFG subjects (Fächer) is imported as a selectable
  `FieldOfScience` row whose description is the official number plus the
  English name, e.g. `111-01 Prehistory and World Archaeology`.
- The subject chosen at project creation is saved on the project's **core
  `Project.field_of_science` foreign key** — no separate plugin model on the
  project. The subject therefore appears everywhere ColdFront uses the field
  of science: the project detail page, the project update form, project
  search, FOS-based reports and the REST API.
- The plugin's only model, `DfgSubject`, is a side table mapping each such
  row to its DFG metadata: the German subject name and the numbers/names of
  the review board (Fachkollegium), subject area (Fachgebiet) and scientific
  discipline (Wissenschaftsbereich). This keeps the hierarchy queryable
  (e.g. "all projects in subject area 34 Geosciences") and powers the
  selection widget.

### The hierarchy

```
Scientific Discipline (Wissenschaftsbereich)      e.g.  2 Life Sciences
└── Subject Area (Fachgebiet)                            21 Biology
    └── Review Board (Fachkollegium)                     213 Zoology
        └── Subject (Fach)                               213-01 Systematics and Morphology (Zoology)
```

### The three-level selection

ColdFront's built-in field of science dropdown is a flat list of all
`FieldOfScience` rows. The plugin replaces the selection field in the
project creation and update forms with **three select2 dropdowns that narrow
each other**, all visible at once:

```
1  Scientific discipline     2  Subject area          3  Subject (Fach)
   4 Wissenschaftsbereiche      14 Fachgebiete           214 Fächer,
                                                         grouped by
                                                         Fachkollegium
```

The boxes are one `<fieldset>` named by its `<legend>` (*Field of Science
(DFG Fachsystematik)*), and they are not a wizard: none of them is hidden,
revealed or disabled. What changes is their *content* — a selection narrows
the options of the other boxes, and because the DFG hierarchy is a tree, a
lower box also answers for the ones above it:

| you pick                    | discipline box     | subject area box        | subject box                                  |
| --------------------------- | ------------------ | ----------------------- | -------------------------------------------- |
| discipline *1*              | all 4, unchanging  | the areas of *1*        | the subjects of *1*, grouped by review board  |
| subject area *21 Biology*   | back-filled to *2* | the areas of *2*        | the subjects of *21*                         |
| subject *213-01 Zoology*    | back-filled to *2* | back-filled to *21*     | the subjects of *21*                         |

Clearing a box widens the boxes below it again — clearing the discipline
also clears the area and the subject, so the three boxes can never
contradict each other — and the discipline box is never narrowed, so it is
always the way into another part of the tree. A project can also be
classified by jumping straight to the subject.

The third box is the actual field of science: **searchable and grouped by
review board (Fachkollegium)** via `<optgroup>` headers:

```
111 Ancient Cultures · Alte Kulturen
    111-01 — Prehistory and World Archaeology · Ur- und Frühgeschichte (weltweit)
    111-02 — Greek and Latin Philology · Griechische und Lateinische Philologie
    …
112 History · Geschichtswissenschaften
    …
```

Both the English and the German names of every level are searchable, so a
German-speaking PI finds "Ur- und Frühgeschichte" as easily as an
English-speaking one finds "Prehistory". The first two boxes are **filters
only**: they carry no `name` attribute, so they are not even submitted — not
validated against the saved value and not stored — whatever they show, only
the subject is saved, on the project's native `Project.field_of_science`
foreign key. Editing a project shows all three boxes already narrowed around
its subject.

The narrowing is progressive enhancement. Without JavaScript all three
controls render fully populated — the nothing-selected state — so the flat,
searchable subject dropdown keeps working on its own (and if a saved value is
rejected, all three boxes are shown unfiltered so the error message stays
visible).
`static/dfg_fachsystematik/dfg_cascade.js` does the narrowing; the hierarchy
travels with the page as a JSON blob embedded next to the subject select, so
there are no AJAX endpoints and no extra views. The script tag is rendered
by the plugin's widget template rather than through `Media`, because
ColdFront renders its forms with crispy's `|crispy` filter, which does not
emit `form.media`.

Prefer the plain single dropdown? Set
`DFG_FACHSYSTEMATIK_CASCADE = False` (see [Settings](#settings)).

The data ships with the plugin
(`src/coldfront_plugin_dfg_fachsystematik/data/Fachsystematik_2024-2028.csv`)
and is the same bilingual CSV used by the
[DFG-Fachsystematik-Ontology](https://github.com/tibonto/DFG-Fachsystematik-Ontology)
project.

### Reusing the selector in custom forms

Any custom form in your ColdFront deployment — allocation forms, user profile
forms, your own views — can offer the DFG subject selection. Add
`DfgCascadeFormMixin` to a form that already has a `field_of_science` field:

```python
from coldfront_plugin_dfg_fachsystematik.forms import DfgCascadeFormMixin

class MyAllocationForm(DfgCascadeFormMixin, forms.ModelForm):
    class Meta:
        model = Allocation
        fields = ["field_of_science", "quantity"]
```

A plain `forms.Form` works the same way; declare the field so the mixin has
something to replace (the queryset you pass is replaced with the DFG
subjects, and an empty one keeps module import free of database access):

```python
from coldfront.core.field_of_science.models import FieldOfScience
from coldfront_plugin_dfg_fachsystematik.forms import DfgCascadeFormMixin

class MyProfileForm(DfgCascadeFormMixin, forms.Form):
    field_of_science = forms.ModelChoiceField(
        queryset=FieldOfScience.objects.none(), required=False
    )
```

The mixin swaps `field_of_science` for `DfgFieldOfScienceChoiceField`
(grouped by review board, bilingual labels, select2) with a widget that
renders the two filter boxes itself. So the whole selection stays **one form
field** — `field_of_science` is the only thing validated, submitted and
stored; the filter boxes carry no `name`, so a form POST cannot even contain
their values. Your own `required`/`disabled` (and, if you declared a
`DfgFieldOfScienceChoiceField`, its `label`/`help_text`) are kept; the
`label`, `help_text` and the embedded hierarchy JSON come from the plugin.

That single field is also what lets crispy draw the group: the widget declares
`use_fieldset`, so `{{ form|crispy }}` wraps the three boxes in one
`<fieldset>` whose `<legend>` is the field's label, and each box carries its
own `<label>`. The form must be rendered by crispy (bootstrap5 pack); without
JavaScript the boxes are simply the complete lists, which is the
nothing-selected state.

The field alone, without the steps, is still available:

```python
from coldfront_plugin_dfg_fachsystematik.forms import DfgFieldOfScienceChoiceField

class MyAllocationForm(forms.Form):
    field_of_science = DfgFieldOfScienceChoiceField(required=False)
```

That one builds its own queryset, optgroups and select2 attributes and is
searchable through ColdFront's global select2 initialization. Declared at
class level it does query the database on import, so in forms loaded early
(e.g. by app config code) prefer the mixin variant above.

Either way the saved value is a plain `FieldOfScience` primary key, so
anything expecting ColdFront's native field-of-science foreign key works with
it directly. Two more things to keep in mind:

- The field is **single-choice**; a multi-select variant is not provided.
- If you wire things yourself and don't want the plugin to touch ColdFront's
  project forms at all, set `DFG_FACHSYSTEMATIK_PATCH_PROJECT_FORM=False`
  (see [Settings](#settings)) and use the plugin purely as a data source.

## Installation

The plugin requires a working ColdFront deployment (tested against
ColdFront 1.1.x). Install it inside your ColdFront environment:

```console
$ uv pip install coldfront-plugin-dfg-fachsystematik
```

ColdFront itself is not a declared dependency, because your deployment
already provides it. If you want to track unreleased changes, install from
the
[GitHub repository](https://github.com/yoshson/coldfront-plugin-dfg-fachsystematik)
instead:

```console
$ uv pip install git+https://github.com/yoshson/coldfront-plugin-dfg-fachsystematik.git
```

Enable the plugin by creating `coldfront/config/plugins/dfg_fachsystematik.py`
in your ColdFront installation:

```python
from coldfront.config.base import INSTALLED_APPS

INSTALLED_APPS += [
    'coldfront_plugin_dfg_fachsystematik',
]
```

and register it in `coldfront/config/settings.py`:

```python
plugin_configs['PLUGIN_DFG_FACHSYSTEMATIK'] = 'plugins/dfg_fachsystematik.py'
```

Then set `PLUGIN_DFG_FACHSYSTEMATIK=True` in your environment (or local
settings) and run migrations:

```console
$ coldfront migrate
```

The initial migration automatically imports the Fachsystematik into the
`FieldOfScience` table. The plugin hooks into the project forms at
application startup — no further wiring is required.

## Refreshing the data

The import is idempotent and non-destructive. To re-import or to load a new
Fachsystematik period (e.g. 2028–2032) from a CSV file:

```console
$ coldfront load_dfg_fachsystematik            # bundled 2024–2028 CSV
$ coldfront load_dfg_fachsystematik --path Fachsystematik_2028-2032.csv
```

Existing subjects are updated in place (matched by DFG number); subjects
absent from the CSV remain in the database. Note that the importer manages
the `description` of the DFG `FieldOfScience` rows — manual edits to those
descriptions in the admin are reverted on the next import.

## Settings

| Setting | Default | Description |
| --- | --- | --- |
| `DFG_FACHSYSTEMATIK_PATCH_PROJECT_FORM` | `True` | Automatically integrate with ColdFront: replace the field of science selection in the project create/update forms with the DFG selector, add it to the project admin change form, and swap in the DFG-aware `FieldOfScience` admin. Set to `False` if you want to wire things up yourself (use `coldfront_plugin_dfg_fachsystematik.forms.DfgCascadeFormMixin` and `admin.DfgFieldOfScienceAdmin`) or use the plugin purely as a data importer. |
| `DFG_FACHSYSTEMATIK_CASCADE` | `True` | Offer the three mutually narrowing dropdowns (discipline, subject area, subject) in front of the subject field. Set to `False` to keep a single flat, searchable select2 dropdown over the 214 subjects; the saved value is the same either way. Requires `DFG_FACHSYSTEMATIK_PATCH_PROJECT_FORM`. |

## Notes on the built-in field of science data

- The prepopulated **NSF `FieldOfScience` rows are left untouched**, and
  existing projects keep their values. Only the create/update forms and the
  admin are narrowed to DFG subjects; `is_selectable` alone does not filter
  the core forms.
- When a project with a legacy NSF value is **edited**, the update form
  offers only DFG subjects, so saving requires choosing a DFG subject —
  a natural way to reclassify legacy projects over time.
- ColdFront's FOS-based reports and searches operate on the
  `description`, i.e. on the 214 DFG subjects (leaf level). Aggregations by
  Fachgebiet/Fachkollegium are possible by joining through the plugin's
  `DfgSubject` side table.

### Interplay with `import_field_of_science_data`

ColdFront's own `import_field_of_science_data` command **deletes and
recreates all `FieldOfScience` rows**. On a fresh setup where that command is
run after `migrate`, the DFG rows created by this plugin's data migration are
wiped — simply re-run `load_dfg_fachsystematik` afterwards to restore them
(the plugin's side table cleans itself up via cascade and is recreated with
the data).

⚠️ Do **not** re-run `import_field_of_science_data` on a database that has
projects: `Project.field_of_science` is `on_delete=CASCADE`, so wiping the
`FieldOfScience` table would delete the projects with it. This is core
ColdFront behavior and applies with or without this plugin; it is mentioned
here because DFG subjects live in the same table.

## Django admin

The plugin adds a *DFG subjects (Fächer)* admin section listing all imported
subjects with their metadata and a link to the underlying `FieldOfScience`
row, filterable by scientific discipline and subject area.

ColdFront's own `FieldOfScience` admin is replaced with a DFG-aware variant:
the list view links each row to its DFG subject metadata, search also matches
DFG numbers and German names, and the canonical
`"<Fachnummer> <English name>"` descriptions of DFG rows are read-only (the
importer enforces them on every load, so manual edits would silently be
reverted — see below). NSF rows remain editable as before, and the row behind
`FieldOfScience.DEFAULT_PK` (the model-level default for new projects) is
kept in place and selectable by the importer.

On the project change page, the field of science is shown with the same
grouped DFG subject selector as the front-end forms, but **without the two
filter boxes** — staff pick a subject directly. Without this, ColdFront 1.1.x
omits `field_of_science` from its hardcoded admin change-form fields, so a
subject could not be seen or corrected in the admin. (Without select2 being
initialized on admin pages, the dropdown degrades to a plain, still-grouped
`<select>`.)

## How the form integration works

ColdFront currently has no extension point for modifying form fields, and
its forms select *all* `FieldOfScience` rows. At application startup
(`AppConfig.ready()`), the plugin therefore:

1. replaces `ProjectCreateView.form_class` with
   `ProjectCreationFormWithDfgFieldOfScience`, which swaps `field_of_science`
   for the DFG selector (whose widget renders the two filter boxes, so the
   whole selection is one `<fieldset>`),
2. wraps `ProjectUpdateView.get_form` to apply the same transformation to the
   generated update form (a no-op if it has no `field_of_science` field, so a
   customized `PROJECT_UPDATE_FIELDS` is respected), and
3. extends `ProjectAdmin` so the project admin change form shows
   `field_of_science` (omitted by ColdFront 1.1.x's `fields_change` tuple)
   with the same grouped selector, via the `formfield_for_foreignkey` hook.
   The admin deliberately gets no filter boxes: staff pick a subject directly.

The three-box wiring is a mixin plus one function in `forms.py`
(`DfgCascadeFormMixin`, `apply_dfg_field_of_science`), the subject widget's
template (`templates/dfg_fachsystematik/widgets/dfg_subject_select.html`,
which renders the filter boxes and embeds the hierarchy JSON) and one static
file (`static/dfg_fachsystematik/dfg_cascade.js`). Run `collectstatic` when
deploying, as with any app static file.

The selection is saved by ColdFront's own ModelForm machinery on the
project's native `field_of_science` foreign key — there is no extra save
step, and the `project_new` signal sees the final value. All patching lives
in `coldfront_plugin_dfg_fachsystematik/patch.py` and is the only module that
needs adapting if ColdFront's internals change.

## Data quirks

The source CSV contains a hyphenation artifact for subject area 34
("Geowissen-schaften"); the importer repairs this to "Geowissenschaften".
Other hyphens in names (e.g. "Hals-Nasen-Ohrenheilkunde") are legitimate and
are preserved.

## Development

```console
$ uv sync
$ uv run pytest
$ uv run ruff check
$ uv run ruff format --check
```

The parser is free of Django imports and covered by unit tests.

### JavaScript tests

`dfg_cascade.js` is covered by `tests/js`, which runs the script in a jsdom
page shaped like the rendered form — including **select2 on top of the
selects**, as ColdFront's bundle initialises it:

```console
$ npm ci
$ npm test
```

select2 emits `change` with jQuery's `trigger()`, which reaches jQuery
handlers but never `addEventListener` listeners; binding the cascade natively
therefore left the other boxes untouched when a value was chosen. The tests
drive that same path, so they fail if a selection stops narrowing the other
boxes. They also cover the back-filling from area and subject, the widening
when a box is cleared, restoring an existing project, the `is-invalid`
fallback after a rejected save, and the no-select2 / no-jQuery / malformed
hierarchy fallbacks.

jQuery and select2 are evaluated inside the jsdom window (not imported into
Node), pinned to the versions ColdFront bundles in its `static/package.json`.
No Python environment is involved; Node 20 or newer is required.

### Integration tests

The Django integration is exercised against a **basic ColdFront test
instance** booted in-process: `tests/integration/settings.py` assembles the
settings from ColdFront's own config fragments, pytest-django creates and
migrates an in-memory SQLite database (running the plugin's data migration),
and the tests drive the real project create/update views with a logged-in
PI. Run them with the `integration` dependency group, which installs
ColdFront 1.1.x:

```console
$ uv sync --group integration
$ uv run pytest tests/integration
```

Without the group, plain `uv run pytest` skips `tests/integration` at
collection time and runs only the parser unit tests.

The repo root contains a minimal `manage.py` pointing at the test instance
settings (pytest-django needs it to locate the project). It also allows
exploring the instance by hand:

```console
$ uv run --group integration python manage.py check
$ DB_URL=sqlite:///coldfront.db uv run --group integration python manage.py migrate
```

