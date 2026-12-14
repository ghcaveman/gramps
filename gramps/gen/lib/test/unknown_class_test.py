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

"""
Loading data that contains object types this version of Gramps doesn't know.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
import json
import unittest
from typing import Any

# -------------------------------------------------------------------------
#
# Gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.lib import Person
from gramps.gen.lib.json_utils import (
    UNKNOWN_CLASSES,
    UnknownObject,
    object_to_string,
    string_to_object,
)


# -------------------------------------------------------------------------
#
# UnknownClassTest
#
# -------------------------------------------------------------------------
class UnknownClassTest(unittest.TestCase):
    """
    Records with unknown object types load and save back unchanged.
    """

    def _person_data(self) -> dict[str, Any]:
        """
        Return the stored form of a new person.
        """
        person = Person()
        person.set_gramps_id("I0001")
        return json.loads(object_to_string(person))

    def test_unknown_object_loads(self) -> None:
        """
        A record with an unknown object loads, holding a placeholder.
        """
        data = self._person_data()
        data["future_field"] = {"_class": "FutureThing", "value": 1}

        person = string_to_object(json.dumps(data))

        self.assertIsInstance(person, Person)
        self.assertEqual(person.get_gramps_id(), "I0001")
        self.assertIsInstance(person.future_field, UnknownObject)
        self.assertGreaterEqual(UNKNOWN_CLASSES.get("FutureThing", 0), 1)

    def test_unknown_object_round_trip(self) -> None:
        """
        Saving a loaded record writes its unknown objects back unchanged.
        """
        data = self._person_data()
        data["future_field"] = {
            "_class": "FutureThing",
            "value": 1,
            "inner": {"_class": "FutureInner", "items": [1, 2]},
        }
        data["attribute_list"].append({"_class": "FutureAttribute", "x": "y"})

        person = string_to_object(json.dumps(data))
        saved = json.loads(object_to_string(person))

        self.assertEqual(saved, data)

    def test_empty_class_name(self) -> None:
        """
        An empty class name is treated as unknown.
        """
        data = self._person_data()
        data["future_field"] = {"_class": "", "value": 1}
        person = string_to_object(json.dumps(data))
        self.assertEqual(person.future_field.class_name, "")


if __name__ == "__main__":
    unittest.main()
