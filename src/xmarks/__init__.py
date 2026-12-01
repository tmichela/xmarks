"""Plot-library-independent annotations stored as xarray JSON attributes."""
from ._validation import ATTR_NAME, VERSION, AnnotationError, schema
from .api import (
    Annotator,
    annotate,
    clear_annotations,
    get_annotations,
    set_annotations,
    validate_annotations,
)

__all__ = ["ATTR_NAME", "VERSION", "AnnotationError", "Annotator", "annotate", "clear_annotations", "get_annotations", "schema", "set_annotations", "validate_annotations"]
