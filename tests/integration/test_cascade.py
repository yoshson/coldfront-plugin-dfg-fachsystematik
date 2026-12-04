"""The three-step selection's data layer: hierarchy, widget and form wiring.

These tests stay below the HTTP layer — the hierarchy handed to the cascade
script, the widget markup that carries it, and the two filter steps the form
mixin adds. The end-to-end behaviour through ColdFront's views is covered by
``test_project_forms.py``.
"""

import json

import pytest
from coldfront.core.field_of_science.models import FieldOfScience
from coldfront.core.project.forms import ProjectCreationForm
from django import forms

from coldfront_plugin_dfg_fachsystematik.forms import (
    CASCADE_FIELD_ORDER,
    DFG_CASCADE_TREE_ID,
    DfgCascadeFormMixin,
    DfgCascadeStepField,
    DfgFieldOfScienceChoiceField,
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

        assert f'id="{DFG_CASCADE_TREE_ID}"' in html
        assert 'type="application/json"' in html
        payload = html.split(f'id="{DFG_CASCADE_TREE_ID}"', 1)[1]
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


class TestFormWiring:
    def test_adds_the_two_filter_steps(self):
        form = ProjectCreationFormWithDfgFieldOfScience()

        assert isinstance(form.fields["dfg_discipline"], DfgCascadeStepField)
        assert isinstance(form.fields["dfg_area"], DfgCascadeStepField)
        assert form.fields["dfg_discipline"].required is False
        assert form.fields["dfg_area"].required is False

    def test_orders_the_steps_before_the_subject(self):
        form = ProjectCreationFormWithDfgFieldOfScience()

        field_order = list(form.fields)
        expected = [name for name in CASCADE_FIELD_ORDER if name in form.fields]
        assert field_order[: len(expected)] == expected

    def test_steps_offer_every_option_without_javascript(self):
        """The script narrows the steps; the markup must not pre-filter them."""
        form = ProjectCreationFormWithDfgFieldOfScience()

        assert len(form.fields["dfg_discipline"].choices) == 5  # 4 + empty
        assert len(form.fields["dfg_area"].choices) == 15  # 14 + empty

    def test_prefills_the_steps_from_an_existing_subject(self, dfg_subject):
        form = ProjectCreationFormWithDfgFieldOfScience(
            initial={"field_of_science": dfg_subject.field_of_science_id}
        )

        assert form.fields["dfg_discipline"].initial == "1"
        assert form.fields["dfg_area"].initial == "11"

    def test_prefills_from_a_field_of_science_instance(self, dfg_subject):
        form = ProjectCreationFormWithDfgFieldOfScience(
            initial={"field_of_science": dfg_subject.field_of_science}
        )

        assert form.fields["dfg_area"].initial == "11"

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

    def test_plain_form_gets_the_three_steps(self):
        class PlainForm(DfgCascadeFormMixin, forms.Form):
            # A lazy queryset, so importing the form needs no database.
            field_of_science = forms.ModelChoiceField(
                queryset=FieldOfScience.objects.none(), required=False
            )
            quantity = forms.IntegerField()

        form = PlainForm()

        assert list(form.fields) == [
            "dfg_discipline",
            "dfg_area",
            "field_of_science",
            "quantity",
        ]
        html = str(form)
        assert "dfg-fachsystematik-tree" in html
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
