"""Form integration: turns ColdFront's field of science selection into a
three-step DFG Fachsystematik subject selector.

The selection is stored on the core ``Project.field_of_science`` foreign key;
this module only changes *how* the subject is picked:

1. scientific discipline (Wissenschaftsbereich, 4 options),
2. subject area (Fachgebiet, 14 options),
3. subject (Fach, 214 options, grouped by review board/Fachkollegium).

Steps 1 and 2 are UI-only filters: ``dfg_discipline`` and ``dfg_area`` are
never validated against the saved value and never stored. The subject remains
the single submitted field, so the saved value is a plain ``FieldOfScience``
primary key as before.

Without JavaScript every control renders fully populated, i.e. the flat,
searchable subject dropdown keeps working on its own; ``dfg_cascade.js``
narrows each step, reveals the next one and filters the subject options. The
hierarchy travels with the page as a JSON blob embedded by the subject widget
— no AJAX endpoints, no extra views.

Set ``DFG_FACHSYSTEMATIK_CASCADE = False`` to keep a single flat select2
dropdown instead.
"""

from typing import ClassVar

from coldfront.core.field_of_science.models import FieldOfScience
from coldfront.core.project.forms import ProjectCreationForm
from django import forms
from django.conf import settings

#: DOM id of the JSON blob carrying the hierarchy to ``dfg_cascade.js``.
DFG_CASCADE_TREE_ID = "dfg-fachsystematik-tree"

#: Fields the cascade inserts, in the order they are shown.
CASCADE_FIELD_ORDER = [
    "title",
    "description",
    "dfg_discipline",
    "dfg_area",
    "field_of_science",
]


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
    """The DFG hierarchy as JSON-serialisable data for the three steps.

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
    """The subject dropdown, plus the hierarchy and script for the cascade.

    The widget renders ``django/forms/widgets/select.html`` unchanged and
    additionally embeds the hierarchy via ``json_script`` (which escapes
    ``</script>`` properly) and loads ``dfg_cascade.js``. The script tag sits
    in the widget template rather than in ``Media`` because ColdFront renders
    its forms with the crispy ``|crispy`` filter, which does not emit
    ``form.media``.
    """

    template_name = "dfg_fachsystematik/widgets/dfg_subject_select.html"

    def __init__(self, attrs=None, choices=(), *, tree=None):
        super().__init__(attrs, choices)
        self.tree = tree if tree is not None else {}

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        context["dfg_tree"] = self.tree
        context["dfg_tree_id"] = DFG_CASCADE_TREE_ID
        return context


class DfgCascadeStepField(forms.ChoiceField):
    """One UI-only filter step in front of the subject select.

    ``required=False`` and never inspected by ColdFront's views: the submitted
    value only narrows the subject list in the browser, so no new validation
    rules and no new form contract. ``data-dfg-step`` lets ``dfg_cascade.js``
    wire the steps without depending on field names.
    """

    def __init__(self, *, step, choices, label, placeholder, **kwargs):
        kwargs.setdefault("required", False)
        kwargs.setdefault("label", label)
        kwargs.setdefault(
            "widget",
            forms.Select(
                attrs={
                    "class": "dfg-select",
                    "data-dfg-step": step,
                    "data-placeholder": placeholder,
                }
            ),
        )
        super().__init__(choices=choices, **kwargs)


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


def dfg_cascade_step_fields(tree):
    """The two filter fields, all options present for the no-JS fallback."""
    return {
        "dfg_discipline": DfgCascadeStepField(
            step="discipline",
            label="Scientific discipline (Wissenschaftsbereich)",
            placeholder="Select a scientific discipline",
            choices=[("", "")]
            + [
                (
                    entry["number"],
                    bilingual_label(
                        entry["number"], entry["name_en"], entry["name_de"]
                    ),
                )
                for entry in tree["disciplines"]
            ],
        ),
        "dfg_area": DfgCascadeStepField(
            step="area",
            label="Subject area (Fachgebiet)",
            placeholder="Select a subject area",
            choices=[("", "")]
            + [
                (
                    entry["number"],
                    bilingual_label(
                        entry["number"], entry["name_en"], entry["name_de"]
                    ),
                )
                for entry in tree["areas"]
            ],
        ),
    }


def cascade_enabled():
    """Whether the three-step selection is active (see README, Settings)."""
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


def apply_dfg_field_of_science(form):
    """Use the DFG subject selector in ``form``, with the cascade if enabled.

    Replaces the form's ``field_of_science`` field (a no-op for forms without
    one, e.g. a customized ``PROJECT_UPDATE_FIELDS``), and inserts the two
    filter steps in front of it. Existing values survive: ``field_of_science``
    validates against the same queryset, and the step selections are prefilled
    server-side from the form's initial subject so they also render correctly
    without JavaScript.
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
    form.fields["field_of_science"] = DfgFieldOfScienceChoiceField(
        widget=DfgSubjectSelectWidget(tree=tree),
        **_replacement_kwargs(existing),
    )

    # model_to_dict stores the foreign key's primary key, but a caller may
    # pass the FieldOfScience instance as initial instead.
    selected = form.initial.get("field_of_science")
    selected = getattr(selected, "pk", selected)
    area_number = tree["subjects"].get(str(selected), {}).get("area", "")
    discipline_number = next(
        (area["discipline"] for area in tree["areas"] if area["number"] == area_number),
        "",
    )

    steps = dfg_cascade_step_fields(tree)
    steps["dfg_discipline"].initial = discipline_number
    steps["dfg_area"].initial = area_number
    form.fields.update(steps)

    # Step order first, then everything else in its original order.
    ordered = [name for name in CASCADE_FIELD_ORDER if name in form.fields]
    form.order_fields(
        ordered + [name for name in form.fields if name not in CASCADE_FIELD_ORDER]
    )


class DfgCascadeFormMixin:
    """Adds the DFG subject selector and its two filter steps to a form."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # The saved value lands on Project.field_of_science natively.
        apply_dfg_field_of_science(self)


class ProjectCreationFormWithDfgFieldOfScience(
    DfgCascadeFormMixin, ProjectCreationForm
):
    """ColdFront's project creation form with the three-step DFG selection."""
