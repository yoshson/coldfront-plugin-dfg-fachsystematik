"""The three-box selection's data layer: hierarchy, widget and form wiring.

These tests stay below the HTTP layer — the hierarchy handed to the cascade
script, the widget markup that carries the three boxes (and the fieldset crispy
renders around them), and the form wiring. The end-to-end behaviour through
ColdFront's views is covered by ``test_project_forms.py``.
"""

import json

import pytest
from coldfront.core.field_of_science.models import FieldOfScience
from coldfront.core.project.forms import ProjectCreationForm
from crispy_forms.templatetags.crispy_forms_filters import as_crispy_form
from django import forms

from coldfront_plugin_dfg_fachsystematik.forms import (
    DfgCascadeFormMixin,
    DfgFieldOfScienceChoiceField,
    DfgSubjectSelectWidget,
    ProjectCreationFormWithDfgFieldOfScience,
    apply_dfg_field_of_science,
    dfg_cascade_tree,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def tree():
    return dfg_cascade_tree()


class TestHierarchy:
    def test_contains_all_three_levels(self, tree):
        assert len(tree["disciplines"]) == 4
        assert len(tree["areas"]) == 14
        assert len(tree["subjects"]) == 214

    def test_levels_are_ordered_by_dfg_number(self, tree):
        assert [entry["number"] for entry in tree["disciplines"]] == [
            "1",
            "2",
            "3",
            "4",
        ]
        assert [entry["number"] for entry in tree["areas"]][:3] == ["11", "12", "21"]

    def test_levels_are_bilingual(self, tree):
        first = tree["disciplines"][0]
        assert first["name_en"] == "Humanities and Social Sciences"
        assert first["name_de"] == "Geistes- und Sozialwissenschaften"

    def test_areas_point_at_their_discipline(self, tree):
        areas = {entry["number"]: entry for entry in tree["areas"]}
        assert areas["21"]["discipline"] == "2"  # Biology → Life Sciences
        assert areas["34"]["discipline"] == "3"  # Geosciences → Natural Sciences

    def test_subjects_point_at_their_area(self, tree, dfg_subject):
        assert tree["subjects"][str(dfg_subject.field_of_science_id)] == {"area": "11"}

    def test_subject_keys_are_strings(self, tree):
        """The keys are <select> option values, so the script can look them up."""
        assert all(isinstance(key, str) for key in tree["subjects"])

    def test_uses_a_given_queryset(self, dfg_subject):
        tree = dfg_cascade_tree(
            [dfg_subject.field_of_science],
        )
        assert len(tree["subjects"]) == 1
        assert len(tree["disciplines"]) == 1
        assert len(tree["areas"]) == 1


class TestSubjectWidget:
    def test_embeds_the_hierarchy_as_json(self):
        form = ProjectCreationFormWithDfgFieldOfScience()
        html = str(form["field_of_science"])

        assert 'id="id_field_of_science_tree"' in html
        assert 'type="application/json"' in html
        payload = html.split('id="id_field_of_science_tree"', 1)[1]
        payload = payload.split(">", 1)[1].split("</script>", 1)[0]
        tree = json.loads(payload)
        assert set(tree) == {"disciplines", "areas", "subjects"}
        assert len(tree["subjects"]) == 214

    def test_loads_the_cascade_script(self):
        form = ProjectCreationFormWithDfgFieldOfScience()
        html = str(form["field_of_science"])

        assert "dfg_fachsystematik/dfg_cascade.js" in html

    def test_keeps_the_subject_options_grouped_by_review_board(self):
        form = ProjectCreationFormWithDfgFieldOfScience()
        html = str(form["field_of_science"])

        assert '<optgroup label="111 Ancient Cultures' in html
        assert 'id="id_field_of_science"' in html

    def test_script_ships_with_the_app_static_files(self):
        """collectstatic must find the script the widget template references."""
        from django.contrib.staticfiles import finders

        assert finders.find("dfg_fachsystematik/dfg_cascade.js")

    def test_declares_a_fieldset_for_crispy(self):
        """crispy can only group a single field, so the widget claims one."""
        form = ProjectCreationFormWithDfgFieldOfScience()

        widget = form.fields["field_of_science"].widget
        assert isinstance(widget, DfgSubjectSelectWidget)
        assert widget.use_fieldset is True

    def test_crispy_wraps_the_selection_in_one_fieldset(self):
        """``{{ form|crispy }}`` gives the three boxes one legend and one group."""
        form = ProjectCreationFormWithDfgFieldOfScience()

        html = str(as_crispy_form(form))

        fieldset = html[html.index("<fieldset") : html.index("</fieldset>")]
        assert "Field of Science (DFG Fachsystematik)" in fieldset
        assert 'id="id_field_of_science_discipline"' in fieldset
        assert 'id="id_field_of_science_area"' in fieldset
        assert 'name="field_of_science"' in fieldset
        # The group is one field, so the help text describes the fieldset.
        assert 'aria-describedby="id_field_of_science_helptext"' in fieldset

    def test_renders_no_fieldset_without_the_cascade(self, settings):
        settings.DFG_FACHSYSTEMATIK_CASCADE = False
        form = ProjectCreationFormWithDfgFieldOfScience()

        assert "<fieldset" not in str(as_crispy_form(form))


class TestFormWiring:
    def test_renders_the_two_filter_boxes_inside_the_widget(self):
        form = ProjectCreationFormWithDfgFieldOfScience()
        html = str(form["field_of_science"])

        # They are not form fields: nothing validates or submits them.
        assert "dfg_discipline" not in form.fields
        assert "dfg_area" not in form.fields
        assert 'id="id_field_of_science_discipline"' in html
        assert 'id="id_field_of_science_area"' in html

    def test_the_filter_boxes_carry_no_name(self):
        """Not submitted is literal: without a name attribute the boxes are
        pure UI — a form POST cannot even contain their values."""
        form = ProjectCreationFormWithDfgFieldOfScience()
        html = str(form["field_of_science"])

        for filter_id in ("discipline", "area"):
            select = html[html.index(f'id="id_field_of_science_{filter_id}"') :]
            select = select[: select.index("</select>")]
            assert " name=" not in select

    def test_announces_the_instance_to_the_script(self):
        """The subject select's data attributes are what the script binds to:
        each one must point at an element the widget actually rendered."""
        form = ProjectCreationFormWithDfgFieldOfScience()
        html = str(form["field_of_science"])

        assert 'data-dfg-discipline="id_field_of_science_discipline"' in html
        assert 'data-dfg-area="id_field_of_science_area"' in html
        assert 'data-dfg-tree="id_field_of_science_tree"' in html

    def test_derives_the_box_ids_from_the_widget_id(self):
        """A prefixed form gets its own set of ids, so two cascades can share
        a page and the script binds each to its own boxes."""
        form = ProjectCreationFormWithDfgFieldOfScience(prefix="allocation")
        html = str(form["field_of_science"])

        assert 'id="id_allocation-field_of_science_discipline"' in html
        assert 'id="id_allocation-field_of_science_area"' in html
        assert 'id="id_allocation-field_of_science_tree"' in html
        assert 'data-dfg-discipline="id_allocation-field_of_science_discipline"' in html
        # The subject select keeps its own prefixed id.
        assert 'id="id_allocation-field_of_science"' in html

    def test_renders_no_cascade_without_an_id(self):
        """With ``auto_id`` off there is nothing for the script to bind to:
        no boxes, no payload, no script tag — just the plain, still grouped
        subject dropdown."""
        form = ProjectCreationFormWithDfgFieldOfScience(auto_id="")
        html = str(form["field_of_science"])

        assert "data-dfg" not in html
        assert "_discipline" not in html
        assert "dfg_cascade.js" not in html
        assert '<optgroup label="111 Ancient Cultures' in html

    def test_orders_the_boxes_discipline_area_subject(self):
        form = ProjectCreationFormWithDfgFieldOfScience()
        html = str(form["field_of_science"])

        assert (
            html.index('id="id_field_of_science_discipline"')
            < html.index('id="id_field_of_science_area"')
            < html.index('name="field_of_science"')
        )

    def test_boxes_offer_every_option_without_javascript(self):
        """The script narrows the boxes; the markup must not pre-filter them."""
        form = ProjectCreationFormWithDfgFieldOfScience()
        html = str(form["field_of_science"])

        discipline = html[html.index('id="id_field_of_science_discipline"') :]
        discipline = discipline[: discipline.index("</select>")]
        area = html[html.index('id="id_field_of_science_area"') :]
        area = area[: area.index("</select>")]

        assert len(discipline.split("<option")) == 6  # 4 + empty + <select
        assert len(area.split("<option")) == 16  # 14 + empty + <select

    def test_prefills_the_boxes_from_an_existing_subject(self, dfg_subject):
        form = ProjectCreationFormWithDfgFieldOfScience(
            initial={"field_of_science": dfg_subject.field_of_science_id}
        )
        html = str(form["field_of_science"])

        assert 'value="1" selected' in html
        assert 'value="11" selected' in html

    def test_prefills_from_a_field_of_science_instance(self, dfg_subject):
        form = ProjectCreationFormWithDfgFieldOfScience(
            initial={"field_of_science": dfg_subject.field_of_science}
        )

        assert 'value="11" selected' in str(form["field_of_science"])

    def test_leaves_forms_without_a_field_of_science_alone(self):
        class OtherForm(forms.Form):
            title = forms.CharField()

        form = OtherForm()
        apply_dfg_field_of_science(form)

        assert list(form.fields) == ["title"]

    def test_can_be_switched_back_to_a_single_dropdown(self, settings):
        settings.DFG_FACHSYSTEMATIK_CASCADE = False
        form = ProjectCreationFormWithDfgFieldOfScience()

        assert "dfg_discipline" not in form.fields
        assert "dfg_area" not in form.fields
        assert "fos-select2" in str(form["field_of_science"])
        # The subject stays the grouped DFG selector.
        assert '<optgroup label="111 Ancient Cultures' in str(form["field_of_science"])

    def test_unchanged_subject_field_semantics(self):
        """The saved value stays a plain FieldOfScience primary key."""
        form = ProjectCreationFormWithDfgFieldOfScience()

        assert isinstance(form, ProjectCreationForm)
        assert (
            form.fields["field_of_science"].queryset.model.__name__ == "FieldOfScience"
        )
        # The model field requires a subject; the swap must not relax that.
        assert form.fields["field_of_science"].required is True


class TestCustomFormIntegration:
    """The documented reuse path: mix the cascade into one's own form."""

    def test_plain_form_gets_the_three_boxes(self):
        class PlainForm(DfgCascadeFormMixin, forms.Form):
            # A lazy queryset, so importing the form needs no database.
            field_of_science = forms.ModelChoiceField(
                queryset=FieldOfScience.objects.none(), required=False
            )
            quantity = forms.IntegerField()

        form = PlainForm()

        # One field, three boxes: the filters live in its widget.
        assert list(form.fields) == ["field_of_science", "quantity"]
        html = str(form["field_of_science"])
        assert 'id="id_field_of_science_discipline"' in html
        assert 'id="id_field_of_science_area"' in html
        assert 'data-dfg-tree="id_field_of_science_tree"' in html
        assert "dfg_fachsystematik/dfg_cascade.js" in html
        assert '<optgroup label="111 Ancient Cultures' in html

    def test_keeps_the_forms_own_required_flag(self):
        """A custom form's ``required=False`` survives the field swap."""

        class OptionalForm(DfgCascadeFormMixin, forms.Form):
            field_of_science = forms.ModelChoiceField(
                queryset=FieldOfScience.objects.none(), required=False
            )

        assert OptionalForm().fields["field_of_science"].required is False
        assert OptionalForm(data={}).is_valid()

    def test_keeps_a_declared_label(self):
        class LabelledForm(DfgCascadeFormMixin, forms.Form):
            field_of_science = DfgFieldOfScienceChoiceField(
                required=False, label="Subject (DFG)"
            )

        assert LabelledForm().fields["field_of_science"].label == "Subject (DFG)"
