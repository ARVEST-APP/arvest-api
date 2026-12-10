"""
Small interfaces for notebooks (Jupyter, Colab): choose documents, choose a folder, show results.

    from arvestapi.widgets import pick_documents, show
    picker = pick_documents(ar, kind="video")      # a list to choose from, under the cell
    # in the next cell:
    docs = picker.documents                        # what was chosen
    show(docs)                                     # thumbnails, with links to open them in Arvest

They need ipywidgets (installed with `pip install arvestapi[widgets]`, already there in Colab).
Without it, or outside a notebook, the same functions ask in the text console instead. To run a
notebook unattended, set ARVEST_PICK to the answer ("1,3,5-8", "all", or words of a title).
"""

from .picker import pick_documents, pick_folder, DocumentPicker, FolderPicker, NothingChosen, choose
from .show import show

__all__ = ["pick_documents", "pick_folder", "show", "choose", "DocumentPicker", "FolderPicker", "NothingChosen"]
