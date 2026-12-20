#
# Gramps - a GTK+/GNOME based genealogy program
#
# Copyright (C) 2000-2006  Donald N. Allingham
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
# You should have received a copy of the GNU General Public License along
# with this program; if not, see <https://www.gnu.org/licenses/>.
#

"""
Provide the interface to allow a person to add a media object to the database.
"""

# -------------------------------------------------------------------------
#
# Standard python modules
#
# -------------------------------------------------------------------------
import os

# -------------------------------------------------------------------------
#
# internationalization
#
# -------------------------------------------------------------------------

# -------------------------------------------------------------------------
#
# GTK/Gnome modules
#
# -------------------------------------------------------------------------
from gi.repository import GdkPixbuf

# -------------------------------------------------------------------------
#
# gramps modules
#
# -------------------------------------------------------------------------
from gramps.gen.const import GRAMPS_LOCALE as glocale

_ = glocale.translation.sgettext
from gramps.gen.const import ICON, THUMBSCALE, USER_HOME
from gramps.gen.config import config
from gramps.gen.gwizard.gwizard_mediafix_entry import (
    STORE_KEY,
    can_store,
    find_existing_media,
    recorded_path,
)
from gramps.gen.gwizard.gwizard_filemerge_medianaming import filename_template
from gramps.gen.utils.file import (
    create_checksum,
    find_file,
    media_path_full,
)
from gramps.gen.mime import get_type
from gramps.gen.utils.thumbnails import get_thumbnail_image
from ..display import display_help
from ..gwizard.gwizard_mediafix_naming import open_naming_settings
from .gwizard_mediafix_entrycheck import name_preview
from ..managedwindow import ManagedWindow
from ..dialog import ErrorDialog, WarningDialog
from ..glade import Glade
from gramps.gen.const import URL_MANUAL_SECT2

# -------------------------------------------------------------------------
#
# Constants
#
# -------------------------------------------------------------------------
WIKI_HELP_PAGE = URL_MANUAL_SECT2
WIKI_HELP_SEC = _("Select_a_media_selector", "manual")

# A larger file is only compared by content when the record is saved, so
# clicking through a folder of videos stays quick.
PREVIEW_CHECK_SIZE = 20 * 1024 * 1024


# -------------------------------------------------------------------------
#
# AddMedia
#
# -------------------------------------------------------------------------
class AddMedia(ManagedWindow):
    """
    Displays the Add Media Dialog window, allowing the user to select
    a file from the file system, while providing a description.
    """

    def __init__(self, dbstate, uistate, track, media, callback=None):
        """
        Create and displays the dialog box

        db - the database in which the new object is to be stored
        The media is updated with the information, and on save, the
        callback function is called
        """
        ManagedWindow.__init__(self, uistate, track, self, modal=True)

        self.dbstate = dbstate
        self.dbase = dbstate.db
        self.obj = media
        self.callback = callback

        self.last_directory = config.get("behavior.addmedia-image-dir")
        self.relative_path = config.get("behavior.addmedia-relative-path")

        self.glade = Glade()
        self.set_window(
            self.glade.toplevel,
            self.glade.get_object("title"),
            _("Select a media object"),
        )
        self.setup_configs("interface.addmedia", 700, 500)

        self.description = self.glade.get_object("photoDescription")
        self.image = self.glade.get_object("image")
        self.file_text = self.glade.get_object("fname")
        if not (self.last_directory and os.path.isdir(self.last_directory)):
            self.last_directory = USER_HOME
        # if existing path, use dir of path
        if not self.obj.get_path() == "":
            fullname = media_path_full(self.dbase, self.obj.get_path())
            dir = os.path.dirname(fullname)
            if os.path.isdir(dir):
                self.last_directory = dir
                self.file_text.select_filename(fullname)
            else:
                self.file_text.set_current_folder(self.last_directory)
        else:
            self.file_text.set_current_folder(self.last_directory)
        if not self.obj.get_description() == "":
            self.description.set_text(self.obj.get_description())

        self.relpath = self.glade.get_object("relpath")
        self.relpath.set_active(self.relative_path)
        self.store = self.glade.get_object("storestd")
        self.store.set_active(config.get(STORE_KEY))
        self.store.connect("toggled", self.cb_update_name_preview)
        self.description.connect("changed", self.cb_update_name_preview)
        self.entry_info = self.glade.get_object("entryinfo")
        self.name_info = self.glade.get_object("namepreview")
        self.glade.get_object("namingsettings").connect(
            "clicked", self.cb_naming_settings
        )
        self.update_entry_info("")
        self.temp_name = ""
        self.object = None

        self.glade.get_object("fname").connect("update_preview", self.on_name_changed)
        self.ok_button = self.glade.get_object("button79")
        self.help_button = self.glade.get_object("button103")
        self.cancel_button = self.glade.get_object("button81")
        self.ok_button.connect("clicked", self.save)
        self.ok_button.set_sensitive(not self.dbase.readonly)
        self.help_button.connect(
            "clicked",
            lambda x: display_help(webpage=WIKI_HELP_PAGE, section=WIKI_HELP_SEC),
        )
        self.cancel_button.connect("clicked", self.close)
        self.show()

    def build_menu_names(self, obj):
        """
        Build the menu name for the window manager.
        """
        return (_("Select media object"), None)

    def save(self, *obj):
        """
        Callback function called when the save button is pressed.
        The media object is updated, and callback called.
        """
        description = str(self.description.get_text())

        if not find_file(self.file_text.get_filename() or ""):
            msgstr = _("Import failed")
            msgstr2 = _("The filename supplied could not be found.")
            ErrorDialog(msgstr, msgstr2, parent=self.window)
            return

        filename = self.file_text.get_filename()
        full_file = filename

        if self.relpath.get_active():
            filename = recorded_path(self.dbase, filename)

        mtype = get_type(full_file)
        description = description or os.path.splitext(os.path.basename(full_file))[0]

        self.obj.set_description(description)
        self.obj.set_mime_type(mtype)
        name = filename
        self.obj.set_path(name)

        self.last_directory = os.path.dirname(full_file)
        self.relative_path = self.relpath.get_active()

        self._cleanup_on_exit()
        if self.callback:
            self.callback(self.obj)
        self.close()

    def on_name_changed(self, *obj):
        """
        Called anytime the filename text window changes. Checks to
        see if the file exists. If it does, the image is loaded into
        the preview window.
        """
        fname = self.file_text.get_filename()
        if not fname:
            return
        filename = fname
        basename = os.path.basename(filename)
        root, ext = os.path.splitext(basename)
        old_title = self.description.get_text()

        if old_title == "" or old_title == self.temp_name:
            self.description.set_text(root)
        self.temp_name = root

        filename = find_file(filename)
        self.update_entry_info(filename)
        if filename:
            mtype = get_type(filename)
            image = get_thumbnail_image(filename, mtype)
            self.image.set_from_pixbuf(image)

    def update_entry_info(self, filename: str) -> None:
        """
        Say what will happen to the chosen file, and whether the family tree
        already has it.
        """
        storable = can_store(self.dbase)
        self.store.set_sensitive(storable)
        info = ""
        if not storable:
            info = _(
                "To keep media files in one folder, set the base media path in "
                "Preferences (Naming settings)."
            )
        if filename:
            small = os.path.getsize(filename) <= PREVIEW_CHECK_SIZE
            found = find_existing_media(
                self.dbase,
                filename,
                create_checksum(filename) if small else "",
                self.obj.get_handle() or None,
            )
            if found:
                media = self.dbase.get_media_from_handle(found)
                info = _("Already in the family tree: [%(id)s] %(title)s") % {
                    "id": media.get_gramps_id(),
                    "title": media.get_description(),
                }
        self.entry_info.set_text(info)
        self.cb_update_name_preview()

    def cb_update_name_preview(self, *_obj: object) -> None:
        """
        Show the name the chosen file will have.
        """
        filename = find_file(self.file_text.get_filename() or "")
        text = ""
        if filename:
            if "{hash}" in filename_template() and (
                os.path.getsize(filename) > PREVIEW_CHECK_SIZE
            ):
                # The hash means reading the whole file at every key press.
                text = _("The file is large: its name is worked out on saving.")
            else:
                text = name_preview(
                    self.dbase,
                    self.uistate,
                    self.track,
                    self.obj,
                    filename,
                    self.description.get_text(),
                    self.store.get_active(),
                )
        self.name_info.set_text(text)

    def cb_naming_settings(self, _button: object) -> None:
        """
        Open the naming settings in Preferences.
        """
        # Preferences shows, and may change, the same check box.
        config.set(STORE_KEY, self.store.get_active())
        open_naming_settings(
            self.uistate, self.dbstate, self.window, self.naming_settings_closed
        )

    def naming_settings_closed(self) -> None:
        """
        Take over what was changed in Preferences.
        """
        self.store.set_active(config.get(STORE_KEY))
        self.update_entry_info(find_file(self.file_text.get_filename() or ""))

    def _cleanup_on_exit(self):
        config.set("behavior.addmedia-image-dir", self.last_directory)
        config.set("behavior.addmedia-relative-path", self.relative_path)
        config.set(STORE_KEY, self.store.get_active())
        config.save()

    # -------------------------------------------------------------------------
    #
    # scale_image
    #
    # -------------------------------------------------------------------------
    def scale_image(self, path, size):
        """
        Scales the image to the specified size
        """

        title_msg = _("Cannot display %s") % path
        detail_msg = _(
            "Gramps is not able to display the image file. "
            "This may be caused by a corrupt file."
        )

        try:
            image1 = GdkPixbuf.Pixbuf.new_from_file(path)
            width = image1.get_width()
            height = image1.get_height()
            scale = size / float(max(width, height))
            return image1.scale_simple(
                int(scale * width), int(scale * height), GdkPixbuf.InterpType.BILINEAR
            )
        except:
            WarningDialog(title_msg, detail_msg, parent=self.window)
            return GdkPixbuf.Pixbuf.new_from_file(ICON)
