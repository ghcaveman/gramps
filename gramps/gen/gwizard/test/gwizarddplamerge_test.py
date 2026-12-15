#
# Gramps - a GTK+/GNOME based genealogy program
#
# Copyright (C) 2026  Kevin White
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program; if not, write to the Free Software
# Foundation, Inc., 51 Franklin Street, Fifth Floor, Boston, MA 02110-1301 USA.
#

"""Unit tests for DPLA merge backend."""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import unittest
from unittest.mock import MagicMock

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.db.utils import make_database
from gramps.gen.db.txn import DbTxn
from gramps.gen.lib import Person, Name, Surname, EventType
from gramps.gen.gwizard.gwizarddplamerge import (
    DPLA_ID_ATTRIBUTE,
    DPLA_REPOSITORY_NAME,
    DplaCatalogInterface,
    DplaGWizard,
    DplaRecordAttacher,
    format_size,
    parse_dpla_date,
)


# ------------------------------------------------------------
#
# TestGwDplaMerge
#
# ------------------------------------------------------------
class TestGwDplaMerge(unittest.TestCase):
    """Test suite for DplaCatalogInterface, DplaGWizard, and DplaRecordAttacher."""

    def setUp(self) -> None:
        """Set up in-memory sqlite test database."""
        self.db = make_database("sqlite")
        self.db.load(":memory:")

    def tearDown(self) -> None:
        """Close database."""
        self.db.close()

    def test_format_size(self) -> None:
        """Test formatting sizes."""
        self.assertEqual(format_size(0), "")
        self.assertEqual(format_size(1024), "1.0 KB")
        self.assertEqual(format_size(1048576 * 2), "2.0 MB")

    def test_parse_dpla_date(self) -> None:
        """Test parsing dates."""
        d1 = parse_dpla_date({"displayDate": "1865-04-15"})
        self.assertIsNotNone(d1)
        assert d1 is not None
        self.assertEqual(d1.get_year(), 1865)

        d2 = parse_dpla_date("1861")
        self.assertIsNotNone(d2)
        assert d2 is not None
        self.assertEqual(d2.get_year(), 1861)

    def test_dpla_catalog_parse_record(self) -> None:
        """Test parse_record normalizes raw DPLA doc."""
        raw_doc = {
            "id": "abc123def456",
            "sourceResource": {
                "title": ["Abraham Lincoln portrait"],
                "creator": ["Brady, Mathew B."],
                "date": {"displayDate": "1864"},
                "description": ["Photograph of President Lincoln."],
                "spatial": [{"city": "Washington", "state": "District of Columbia"}],
            },
            "isShownAt": "https://dp.la/item/abc123def456",
            "object": "https://dp.la/thumb/abc123def456.jpg",
            "dataProvider": "National Portrait Gallery",
        }
        parsed = DplaCatalogInterface.parse_record(raw_doc)
        self.assertEqual(parsed["id"], "abc123def456")
        self.assertEqual(parsed["title"], "Abraham Lincoln portrait")
        self.assertEqual(parsed["year"], 1864)
        self.assertEqual(parsed["data_provider"], "National Portrait Gallery")
        self.assertEqual(parsed["city"], ["Washington"])
        self.assertTrue(len(parsed["digital_objects"]) >= 1)

    def test_parse_record_subjects_dates_and_places(self) -> None:
        """Subjects, the date span and states from place names are kept."""
        raw_doc = {
            "id": "abc123",
            "sourceResource": {
                "title": "Thackeray family letters",
                "subject": [
                    {"name": "Thackeray, Oswin, 1851-1922"},
                    {"name": "Mills"},
                ],
                "date": [{"displayDate": "1880-1895", "begin": "1880", "end": "1895"}],
                "spatial": [{"name": "Erie (Pa.)"}, {"name": "United States"}],
            },
        }
        parsed = DplaCatalogInterface.parse_record(raw_doc)
        self.assertEqual(parsed["subjects"], ["Thackeray, Oswin, 1851-1922", "Mills"])
        self.assertEqual(parsed["year"], 1880)
        self.assertEqual(parsed["year_end"], 1895)
        self.assertEqual(parsed["state"], ["Pennsylvania"])

    def test_search_parameters_are_valid(self) -> None:
        """Bad years are padded or left out; long searches are cut."""
        from gramps.gen.gwizard.gwizarddplamerge import _date_param, _query_param

        self.assertEqual(_date_param("1850"), "1850")
        self.assertEqual(_date_param(850), "0850")
        self.assertEqual(_date_param("1850-05"), "1850-05")
        self.assertEqual(_date_param("abt 1850"), "")
        self.assertEqual(_date_param(""), "")
        phrase = '"Wilhelmina Featherstonehaugh"'
        long_query = " OR ".join([phrase] * 10)
        cut = _query_param(long_query)
        self.assertLessEqual(len(cut), 200)
        self.assertTrue(cut.endswith('"'))
        self.assertEqual(_query_param("  Oswin   Thackeray "), "Oswin Thackeray")

        session = MagicMock()
        session.get.return_value = MagicMock(status_code=200, headers={})
        session.get.return_value.json.return_value = {"count": 0, "docs": []}
        client = DplaCatalogInterface(
            api_key="k", usage=MagicMock(**{"blocked.return_value": False})
        )
        client.session = session
        client.search_items(query=long_query, start_year="950", end_year="soon")
        params = session.get.call_args.kwargs["params"]
        self.assertLessEqual(len(params["q"]), 200)
        self.assertEqual(params["sourceResource.date.after"], "0950")
        self.assertNotIn("sourceResource.date.before", params)

    def test_dpla_gwizard_load(self) -> None:
        """Test DplaGWizard loading hits into in-memory database."""
        raw_doc = {
            "id": "item-999",
            "sourceResource": {
                "title": "Abraham Lincoln Letter",
                "date": {"displayDate": "1863"},
                "description": ["Letter from Abraham Lincoln to Horace Greeley."],
            },
            "dataProvider": "Library of Congress",
        }
        wizard = DplaGWizard(self.db)
        connected = wizard.connect(query="Abraham Lincoln", hits=[raw_doc])
        self.assertTrue(connected)

        people = wizard.load()
        self.assertTrue(len(people) >= 1)
        p = people[0]
        pname = p.get_primary_name()
        self.assertEqual(pname.get_first_name(), "Abraham")
        self.assertEqual(pname.get_surname_list()[0].get_surname(), "Lincoln")

        # The records are in their own database; the tree is untouched.
        self.assertIs(wizard.db, self.db)
        source_db = wizard.context["source_db"]
        self.assertIsNot(source_db, self.db)
        self.assertEqual(self.db.get_number_of_people(), 0)
        repo = next(source_db.iter_repositories(), None)
        self.assertIsNotNone(repo)
        assert repo is not None
        self.assertEqual(repo.get_name(), DPLA_REPOSITORY_NAME)

        wizard.close()
        self.assertNotIn("source_db", wizard.context)
        # Closing left the Family Tree open.
        self.assertEqual(self.db.get_number_of_people(), 0)

    def test_close_before_load_keeps_tree_open(self) -> None:
        """Closing a wizard that loaded nothing does not close the tree."""
        wizard = DplaGWizard(self.db)
        wizard.close()
        self.assertEqual(self.db.get_number_of_people(), 0)

    def test_dpla_record_attacher(self) -> None:
        """Test DplaRecordAttacher attaching record to existing Person."""
        person = Person()
        name = Name()
        name.set_first_name("Abraham")
        s = Surname()
        s.set_surname("Lincoln")
        name.add_surname(s)
        person.set_primary_name(name)

        with DbTxn("Add Person", self.db) as trans:
            p_handle = self.db.add_person(person, trans)

        parsed = {
            "id": "dpla-item-42",
            "title": "Abraham Lincoln in Illinois",
            "date_str": "1858",
            "year": 1858,
            "data_provider": "Illinois State Historical Library",
            "web_url": "https://dp.la/item/dpla-item-42",
            "description": ["Historical accounts of Abraham Lincoln in Springfield."],
            "digital_objects": [],
        }

        mock_session = MagicMock()
        attacher = DplaRecordAttacher(self.db, session=mock_session)

        review = attacher.review(p_handle, parsed)
        self.assertFalse(review.citation_on_person)

        res = attacher.attach_record(
            person_handle=p_handle,
            parsed=parsed,
            event_type=EventType(EventType.RESIDENCE),
        )
        self.assertTrue(res.repository_created)
        self.assertTrue(res.source_created)
        self.assertTrue(res.citation_created)
        self.assertTrue(res.person_linked)
        self.assertTrue(res.event_created)

        cit = self.db.get_citation_from_handle(res.citation_handle)
        self.assertIsNotNone(cit)
        assert cit is not None
        dpla_attrs = [
            str(a.get_value())
            for a in cit.get_attribute_list()
            if str(a.get_type()) == DPLA_ID_ATTRIBUTE
        ]
        self.assertIn("dpla-item-42", dpla_attrs)

    def test_preview_path(self) -> None:
        """Previews use the tree's copy, else a temporary download."""
        import os
        import tempfile

        from gramps.gen.gwizard.gwizarddplamerge import ImageStatus

        resp = MagicMock(status_code=200)
        resp.iter_content.return_value = [b"jpegdata"]
        session = MagicMock()
        session.get.return_value = resp
        attacher = DplaRecordAttacher(self.db, session=session)
        parsed = {"id": "prev-1", "title": "Mill workers"}
        image = ImageStatus(0, "prev-1_img", "prev-1.jpg", 0, "https://x/t.jpg", "")

        path = attacher.preview_path(parsed, image)
        self.assertTrue(os.path.isfile(path))
        self.assertIn(os.path.join("GWizardDPLA", "preview", "prev-1"), path)
        self.assertNotEqual(path, attacher.download_path(parsed, image))
        # A second preview reuses the file.
        self.assertEqual(attacher.preview_path(parsed, image), path)
        self.assertEqual(session.get.call_count, 1)
        os.remove(path)

        image.url = ""
        self.assertEqual(attacher.preview_path(parsed, image), "")

        # An image the tree has is shown from the tree.
        from gramps.gen.lib import Media

        with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as handle:
            handle.write(b"local")
        media = Media()
        media.set_path(handle.name)
        with DbTxn("Add Media", self.db) as trans:
            image.media_handle = self.db.add_media(media, trans)
        self.assertEqual(attacher.preview_path(parsed, image), handle.name)
        os.remove(handle.name)


if __name__ == "__main__":
    unittest.main()
