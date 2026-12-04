"""PI-facing project forms offer and save DFG subjects.

These tests drive ColdFront's real project create/update views with the
Django test client, so they cover the whole patched stack: view → form →
three-box selection → grouped select2 widget → validation → save on the core
``Project.field_of_science`` foreign key.

``TestScriptContracts`` additionally pins the contracts between this
server-rendered markup and ``dfg_cascade.js``: the jsdom suite runs the
script against hand-written markup that resembles these pages, and these
tests keep that resemblance honest, so a template-pack or widget change
fails here instead of in a browser.
"""

import json
import re

import pytest
from coldfront.core.field_of_science.models import FieldOfScience
from coldfront.core.project.models import Project, ProjectStatusChoice
from django.urls import reverse

from coldfront_plugin_dfg_fachsystematik.forms import dfg_cascade_tree

pytestmark = pytest.mark.django_db


def select_html(html, field_id):
    """The markup of one <select>, to assert on its options in isolation."""
    start = html.index(f'id="{field_id}"')
    return html[start : html.index("</select>", start)]


@pytest.fixture
def project(pi_user, dfg_subject):
    """An existing project of the PI, classified with a DFG subject."""
    return Project.objects.create(
        title="Existing project",
        pi=pi_user,
        status=ProjectStatusChoice.objects.get(name="New"),
        field_of_science=dfg_subject.field_of_science,
    )


class TestProjectCreateForm:
    def test_offers_grouped_dfg_subjects(self, pi_client):
        response = pi_client.get(reverse("project-create"))
        assert response.status_code == 200
        html = response.content.decode()

        # The select2 widget class is what ColdFront's templates initialize.
        assert "fos-select2" in html
        # Options are grouped by review board (Fachkollegium) ...
        assert "<optgroup" in html
        assert "111 Ancient Cultures · Alte Kulturen" in html
        # ... and labelled bilingually, so both languages are searchable.
        assert (
            "111-01 Prehistory and World Archaeology "
            "· Ur- und Frühgeschichte (weltweit)" in html
        )

    def test_offers_only_dfg_subjects(self, pi_client):
        """Non-DFG fields of science (e.g. ColdFront's NSF rows) are not
        offered, even when selectable."""
        FieldOfScience.objects.create(
            description="Some legacy NSF field", is_selectable=True
        )
        response = pi_client.get(reverse("project-create"))
        html = response.content.decode()

        assert "Some legacy NSF field" not in html
        # The default row (FieldOfScience.DEFAULT_PK) is selectable but is
        # not a DFG subject, so it must not appear either.
        assert f">{FieldOfScience.DEFAULT_PK}" not in html

    def test_create_project_saves_dfg_subject(self, pi_client, pi_user, dfg_subject):
        response = pi_client.post(
            reverse("project-create"),
            data={
                "title": "DFG classified project",
                "description": "Created through the real view.",
                "field_of_science": dfg_subject.field_of_science.pk,
            },
        )
        assert response.status_code == 302

        project = Project.objects.get(title="DFG classified project")
        assert project.pi == pi_user
        assert project.field_of_science == dfg_subject.field_of_science
        # ColdFront adds the PI as an active manager on creation.
        assert project.projectuser_set.filter(
            user=pi_user, role__name="Manager", status__name="Active"
        ).exists()

    def test_create_project_rejects_non_dfg_subject(self, pi_client):
        """Only DFG subjects pass validation; other FieldOfScience rows
        (here the DEFAULT_PK row) are rejected."""
        response = pi_client.post(
            reverse("project-create"),
            data={
                "title": "Must not be created",
                "description": "",
                "field_of_science": FieldOfScience.DEFAULT_PK,
            },
        )
        assert response.status_code == 200  # the form is re-rendered
        assert not Project.objects.filter(title="Must not be created").exists()

    def test_offers_the_three_box_selection(self, pi_client):
        response = pi_client.get(reverse("project-create"))
        html = response.content.decode()

        # The boxes come in hierarchy order and are one group, labelled by the
        # subject field's legend ...
        assert (
            html.index('id="id_field_of_science_discipline"')
            < html.index('id="id_field_of_science_area"')
            < html.index('name="field_of_science"')
        )
        fieldset = html[html.index("<fieldset") : html.index("</fieldset>")]
        assert "Field of Science (DFG Fachsystematik)" in fieldset
        assert 'name="field_of_science"' in fieldset
        # ... offer every level's options (the script narrows them) ...
        discipline_select = select_html(html, "id_field_of_science_discipline")
        assert "4 Engineering Sciences · Ingenieurwissenschaften" in discipline_select
        assert len(discipline_select.split("<option")) == 6  # 4 + empty + <select
        area_select = select_html(html, "id_field_of_science_area")
        assert "21 Biology · Biologie" in area_select
        # ... and announce themselves to the script, which binds each instance
        # through the data attributes and the hierarchy JSON they point at.
        assert 'data-dfg-discipline="id_field_of_science_discipline"' in html
        assert 'id="id_field_of_science_tree"' in html
        assert "dfg_fachsystematik/dfg_cascade.js" in html

    def test_ignores_the_step_values(self, pi_client, dfg_subject):
        """The steps are UI-only: a crafted request may post their keys (even
        inconsistently with the chosen subject) — nothing validates or stores
        them."""
        assert dfg_subject.area_number == "11"
        response = pi_client.post(
            reverse("project-create"),
            data={
                "title": "Steps do not matter",
                "description": "The step values are only filters.",
                # discipline 3 / area 21 do not contain subject 111-01.
                "dfg_discipline": "3",
                "dfg_area": "21",
                "field_of_science": dfg_subject.field_of_science.pk,
            },
        )
        assert response.status_code == 302

        project = Project.objects.get(title="Steps do not matter")
        assert project.field_of_science == dfg_subject.field_of_science

    def test_can_be_switched_back_to_a_single_dropdown(self, pi_client, settings):
        settings.DFG_FACHSYSTEMATIK_CASCADE = False
        response = pi_client.get(reverse("project-create"))
        html = response.content.decode()

        assert "data-dfg" not in html
        assert "id_field_of_science_tree" not in html
        assert "dfg_fachsystematik/dfg_cascade.js" not in html
        assert "fos-select2" in html


class TestProjectUpdateForm:
    def test_shows_current_subject_selected(self, pi_client, project):
        response = pi_client.get(reverse("project-update", args=[project.pk]))
        assert response.status_code == 200
        html = response.content.decode()

        assert "fos-select2" in html
        assert f'value="{project.field_of_science.pk}" selected' in html

    def test_prefills_the_boxes_from_the_current_subject(self, pi_client, project):
        """Editing renders the boxes narrowed around the project's subject, so
        the selection is in the right state even without JavaScript."""
        response = pi_client.get(reverse("project-update", args=[project.pk]))
        html = response.content.decode()

        discipline_select = select_html(html, "id_field_of_science_discipline")
        assert 'value="1" selected' in discipline_select
        area_select = select_html(html, "id_field_of_science_area")
        assert 'value="11" selected' in area_select

    def test_update_changes_subject(self, pi_client, project):
        new_subject = (
            FieldOfScience.objects.filter(dfg_subject__isnull=False)
            .exclude(pk=project.field_of_science.pk)
            .first()
        )
        response = pi_client.post(
            reverse("project-update", args=[project.pk]),
            data={
                "title": project.title,
                "description": "Updated through the real view.",
                "field_of_science": new_subject.pk,
            },
        )
        assert response.status_code == 302

        project.refresh_from_db()
        assert project.field_of_science == new_subject

    def test_update_rejects_non_dfg_subject(self, pi_client, project):
        response = pi_client.post(
            reverse("project-update", args=[project.pk]),
            data={
                "title": project.title,
                "description": "",
                "field_of_science": FieldOfScience.DEFAULT_PK,
            },
        )
        assert response.status_code == 200

        project.refresh_from_db()
        assert project.field_of_science.dfg_subject.number == "111-01"


def _data_attribute(html, name):
    """The value of the subject select's ``data-dfg-*`` attribute."""
    match = re.search(rf'{name}="([^"]+)"', html)
    assert match, f"the subject select is missing its {name} attribute"
    return match.group(1)


def _payload_of(html):
    """The hierarchy the page embedded, parsed."""
    tree_id = _data_attribute(html, "data-dfg-tree")
    opening_tag = f'<script id="{tree_id}" type="application/json">'
    payload = html.split(opening_tag, 1)[1]
    return json.loads(payload.split("</script>", 1)[0])


class TestScriptContracts:
    def test_the_data_attributes_point_at_the_boxes_and_the_payload(self, pi_client):
        """The script resolves every element it needs through the subject
        select's data attributes; each must name a rendered element of the
        kind the script expects."""
        html = pi_client.get(reverse("project-create")).content.decode()

        for name in ("data-dfg-discipline", "data-dfg-area"):
            assert f'<select id="{_data_attribute(html, name)}"' in html
        assert (
            f'<script id="{_data_attribute(html, "data-dfg-tree")}" '
            'type="application/json">' in html
        )

    def test_the_payload_is_the_hierarchy_the_tree_builder_makes(self, pi_client):
        html = pi_client.get(reverse("project-create")).content.decode()

        assert _payload_of(html) == dfg_cascade_tree()

    def test_a_rejected_subject_re_renders_with_nothing_selected(self, pi_client):
        """The rejected value is not among the choices, so the re-render shows
        nothing selected: the script's restore therefore leaves every box
        unfiltered, with the error message visible. The data attributes must
        survive the re-render, or the boxes would stop narrowing from here on.
        """
        response = pi_client.post(
            reverse("project-create"),
            data={
                "title": "Rejected subject",
                "description": "The form is re-rendered.",
                "field_of_science": FieldOfScience.DEFAULT_PK,
            },
        )
        assert response.status_code == 200
        html = response.content.decode()

        select = select_html(html, "id_field_of_science")
        assert " selected" not in select
        assert 'data-dfg-tree="id_field_of_science_tree"' in select

    def test_the_cascade_is_announced_on_the_edit_form(self, pi_client, project):
        html = pi_client.get(
            reverse("project-update", args=[project.pk])
        ).content.decode()

        assert html.count('data-dfg-tree="id_field_of_science_tree"') == 1
        assert _payload_of(html) == dfg_cascade_tree()
