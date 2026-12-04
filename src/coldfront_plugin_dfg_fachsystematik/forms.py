"""Form integration: turns ColdFront's field of science selection into a
three-box DFG Fachsystematik subject selector.

The selection is stored on the core ``Project.field_of_science`` foreign key;
this module only changes *how* the subject is picked:

1. scientific discipline (Wissenschaftsbereich, 4 options),
2. subject area (Fachgebiet, 14 options),
3. subject (Fach, 214 options, grouped by review board/Fachkollegium).

Steps 1 and 2 are UI-only filters: they are not form fields at all — they
carry no name, so they are not even submitted, never validated and never
stored. The subject remains the single submitted field, so the saved value is
a plain ``FieldOfScience`` primary key as before.

All three boxes render at once and are always enabled, for every visitor:
without JavaScript they are simply the complete lists, i.e. the
nothing-selected state, and the flat, searchable subject dropdown keeps
working on its own. ``dfg_cascade.js`` then narrows each box's options by the
selections made in the others. The hierarchy travels with the page as a JSON
blob embedded by the subject widget — no AJAX endpoints, no extra views.

The three boxes are one form field, so crispy can wrap them in a single
``<fieldset>`` whose ``<legend>`` is the field's label: the widget template
renders the two filter boxes itself and declares ``use_fieldset``.

Nothing of the cascade is global: the filter boxes and the hierarchy blob get
their ids from the subject select's own id (so a prefixed form gets its own
set, and two cascades can share a page), and the subject select announces
them to the script through ``data-dfg-*`` attributes. A form rendered
without ids (``auto_id`` off) therefore gets no cascade at all — just the
plain, still searchable subject dropdown.

Set ``DFG_FACHSYSTEMATIK_CASCADE = False`` to keep a single flat select2
dropdown instead.
"""

from typing import ClassVar

from coldfront.core.field_of_science.models import FieldOfScience
from coldfront.core.project.forms import ProjectCreationForm
from django import forms
from django.conf import settings

#: Label of the third box; the field's own label is the fieldset legend.
SUBJECT_STEP_LABEL = "Subject (Fach)"


def board_group_label(dfg_subject):
    """Optgroup label for a subject's review board (Fachkollegium)."""
    return (
        f"{dfg_subject.board_number} {dfg_subject.board_name_en}"
        f" · {dfg_subject.board_name_de}"
    )


def subject_option_label(field_of_science):
    """Dropdown label for a subject, bilingual so both languages are searchable."""
    dfg_subject = field_of_science.dfg_subject
    return f"{field_of_science.description} · {dfg_subject.name_de}"


def bilingual_label(number, name_en, name_de):
    """Label for a hierarchy level, searchable in both languages."""
    return f"{number} {name_en} · {name_de}"


def dfg_subject_queryset():
    """All ColdFront fields of science that are DFG subjects, in hierarchy order."""
    return (
        FieldOfScience.objects.filter(dfg_subject__isnull=False)
        .select_related("dfg_subject")
        .order_by("dfg_subject__board_number", "dfg_subject__number")
    )


def _number_key(number):
    """Sort DFG numbers ("1", "11", "111") numerically, not lexically."""
    try:
        return (0, int(number))
    except (TypeError, ValueError):  # pragma: no cover - defensive
        return (1, 0)


def dfg_cascade_tree(queryset=None):
    """The DFG hierarchy as JSON-serialisable data for the three boxes.

    Args:
        queryset: iterable of ``FieldOfScience`` rows with ``dfg_subject``;
            defaults to all DFG subjects.

    Returns:
        dict: ``disciplines`` and ``areas`` (ordered by DFG number, with
        bilingual names, areas pointing at their discipline) and ``subjects``
        mapping each field-of-science primary key — as a string, because that
        is what a ``<select>`` option value is — to its subject area number.
    """
    if queryset is None:
        queryset = dfg_subject_queryset()

    disciplines = {}
    areas = {}
    subjects = {}
    for field_of_science in queryset:
        dfg_subject = field_of_science.dfg_subject
        disciplines.setdefault(
            dfg_subject.discipline_number,
            {
                "number": dfg_subject.discipline_number,
                "name_en": dfg_subject.discipline_name_en,
                "name_de": dfg_subject.discipline_name_de,
            },
        )
        areas.setdefault(
            dfg_subject.area_number,
            {
                "number": dfg_subject.area_number,
                "name_en": dfg_subject.area_name_en,
                "name_de": dfg_subject.area_name_de,
                "discipline": dfg_subject.discipline_number,
            },
        )
        subjects[str(field_of_science.pk)] = {"area": dfg_subject.area_number}

    return {
        "disciplines": sorted(
            disciplines.values(),
            key=lambda entry: _number_key(entry["number"]),
        ),
        "areas": sorted(areas.values(), key=lambda entry: _number_key(entry["number"])),
        "subjects": subjects,
    }


class DfgSubjectSelectWidget(forms.Select):
    """The whole DFG selection: two filter boxes, the subject, the hierarchy.

    The widget renders the two filter boxes and ``django/forms/widgets/
    select.html`` for the subject, embeds the hierarchy via ``json_script``
    (which escapes ``</script>`` properly) and loads ``dfg_cascade.js``. The
    script tag sits in the widget template rather than in ``Media`` because
    ColdFront renders its forms with the crispy ``|crispy`` filter, which does
    not emit ``form.media``.

    ``use_fieldset`` makes crispy wrap all three boxes in one ``<fieldset>``
    with the field's label as its ``<legend>``; the boxes are not separate form
    fields, which is also why the filters are never validated or submitted.

    The cascade is tied to the subject select's own id: the filter boxes get
    ids derived from it (``<id>_discipline``, ``<id>_area``) as does the
    hierarchy blob (``<id>_tree``), and ``data-dfg-*`` attributes on the
    subject select point the script at all three. A prefixed form therefore
    gets its own cascade, and two of them can share a page; a widget without
    an id (``auto_id`` off) or without a hierarchy renders the plain subject
    select only.
    """

    template_name = "dfg_fachsystematik/widgets/dfg_subject_select.html"
    use_fieldset = True

    def __init__(self, attrs=None, choices=(), *, tree=None, discipline="", area=""):
        super().__init__(attrs, choices)
        self.tree = tree if tree is not None else {}
        self.discipline = str(discipline or "")
        self.area = str(area or "")

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        subject_id = context["widget"]["attrs"].get("id")
        if not subject_id or not self.tree:
            return context

        steps = dfg_cascade_steps(self.tree, discipline=self.discipline, area=self.area)
        for step in steps:
            step["id"] = f"{subject_id}_{step['key']}"
            context["widget"]["attrs"][f"data-dfg-{step['key']}"] = step["id"]
        tree_id = f"{subject_id}_tree"
        context["widget"]["attrs"]["data-dfg-tree"] = tree_id
        context["dfg_steps"] = steps
        context["dfg_tree"] = self.tree
        context["dfg_tree_id"] = tree_id
        context["dfg_subject_label"] = SUBJECT_STEP_LABEL
        return context


class DfgFieldOfScienceChoiceField(forms.ModelChoiceField):
    """A ModelChoiceField over FieldOfScience, grouped by review board.

    ChoiceWidget.optgroups renders entries whose label is a list/tuple as
    <optgroup>, so ModelChoiceField's flat iterator is replaced with grouped
    choices below. Validation stays queryset-based and untouched.

    NOTE: the queryset setter of ModelChoiceField forwards the choices to the
    widget, so the choices getter runs once per field instantiation; the
    queryset caches its rows, so repeated access is cheap.
    """

    default_widget_attrs: ClassVar[dict[str, str]] = {
        "class": "fos-select2",
        "data-placeholder": "Select a subject (Fach)",
    }

    def __init__(self, *, queryset=None, **kwargs):
        kwargs.setdefault("label", "Field of Science (DFG Fachsystematik)")
        kwargs.setdefault(
            "help_text",
            "Select the subject (Fach) that best describes this project "
            "according to the DFG classification of scientific disciplines "
            "(Fachsystematik 2024–2028).",
        )
        kwargs.setdefault("empty_label", "")
        if queryset is None:
            queryset = dfg_subject_queryset()
        super().__init__(queryset, **kwargs)
        for attr, value in self.default_widget_attrs.items():
            self.widget.attrs.setdefault(attr, value)

    @property
    def choices(self):
        # Build grouped choices: [(group_label, [(pk, label), ...]), ...].
        grouped = []
        for field_of_science in self.queryset:
            group = board_group_label(field_of_science.dfg_subject)
            if not grouped or grouped[-1][0] != group:
                grouped.append((group, []))
            grouped[-1][1].append(
                (field_of_science.pk, subject_option_label(field_of_science))
            )
        if self.empty_label is not None:
            grouped.insert(0, ("", self.empty_label))
        return grouped

    @choices.setter
    def choices(self, value):
        # Mirror ChoiceField._set_choices for anyone assigning choices
        # manually: forward them to the widget for rendering.
        self.widget.choices = value

    def label_from_instance(self, obj):
        return subject_option_label(obj)


def dfg_cascade_level_options(entries):
    """One ``<option>`` per hierarchy level, bilingual and with an empty one."""
    return [("", "")] + [
        (
            entry["number"],
            bilingual_label(entry["number"], entry["name_en"], entry["name_de"]),
        )
        for entry in entries
    ]


def dfg_cascade_steps(tree, *, discipline="", area=""):
    """The two filter boxes the widget template renders, as plain data.

    All options are always present — that is the no-JavaScript fallback; the
    script narrows them in the browser. ``selected`` carries the state of an
    existing project so the boxes also render correctly without JavaScript.
    ``key`` is what the boxes' ids are derived from at render time, alongside
    the data attributes that point the script at them. The boxes carry no
    name, so nothing of them is ever submitted.
    """
    return [
        {
            "key": "discipline",
            "label": "Scientific discipline (Wissenschaftsbereich)",
            "placeholder": "Select a scientific discipline",
            "selected": str(discipline or ""),
            "options": dfg_cascade_level_options(tree["disciplines"]),
        },
        {
            "key": "area",
            "label": "Subject area (Fachgebiet)",
            "placeholder": "Select a subject area",
            "selected": str(area or ""),
            "options": dfg_cascade_level_options(tree["areas"]),
        },
    ]


def cascade_enabled():
    """Whether the three-box selection is active (see README, Settings)."""
    return bool(getattr(settings, "DFG_FACHSYSTEMATIK_CASCADE", True))


def _replacement_kwargs(field):
    """Carry a form's own decisions about its field over to the DFG one.

    ``required`` and ``disabled`` are declared by whoever wrote the form (or
    derived from the model field) and must survive the swap. Label and help
    text are only kept when the field was already a
    ``DfgFieldOfScienceChoiceField``; for model-generated fields the plugin's
    own bilingual wording is the point.
    """
    kwargs = {"required": field.required, "disabled": field.disabled}
    if isinstance(field, DfgFieldOfScienceChoiceField):
        kwargs["label"] = field.label
        kwargs["help_text"] = field.help_text
    return kwargs


def _initial_hierarchy(form, tree):
    """The (discipline, area) numbers of ``form``'s initial subject, if any.

    ``model_to_dict`` stores the foreign key's primary key, but a caller may
    pass the ``FieldOfScience`` instance as initial instead. A subject that is
    not a DFG subject — or none at all — leaves both filters empty.
    """
    selected = form.initial.get("field_of_science")
    if selected is None:
        return "", ""
    selected = getattr(selected, "pk", selected)
    area_number = tree["subjects"].get(str(selected), {}).get("area", "")
    disciplines = {area["number"]: area["discipline"] for area in tree["areas"]}
    return disciplines.get(area_number, ""), area_number


def apply_dfg_field_of_science(form):
    """Use the DFG subject selector in ``form``, with the cascade if enabled.

    Replaces the form's ``field_of_science`` field (a no-op for forms without
    one, e.g. a customized ``PROJECT_UPDATE_FIELDS``). With the cascade enabled
    the replacement widget renders the two filter boxes as well, so the whole
    selection is one field — and one ``<fieldset>``. Existing values survive:
    ``field_of_science`` validates against the same queryset, and the filters
    are prefilled server-side from the form's initial subject so they also
    render correctly without JavaScript.
    """
    if "field_of_science" not in form.fields:
        return

    existing = form.fields["field_of_science"]

    if not cascade_enabled():
        form.fields["field_of_science"] = DfgFieldOfScienceChoiceField(
            **_replacement_kwargs(existing),
        )
        return

    tree = dfg_cascade_tree()
    discipline_number, area_number = _initial_hierarchy(form, tree)

    form.fields["field_of_science"] = DfgFieldOfScienceChoiceField(
        widget=DfgSubjectSelectWidget(
            tree=tree, discipline=discipline_number, area=area_number
        ),
        **_replacement_kwargs(existing),
    )


class DfgCascadeFormMixin:
    """Turns a form's ``field_of_science`` into the DFG subject selector."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # The saved value lands on Project.field_of_science natively.
        apply_dfg_field_of_science(self)


class ProjectCreationFormWithDfgFieldOfScience(
    DfgCascadeFormMixin, ProjectCreationForm
):
    """ColdFront's project creation form with the DFG subject selection."""
