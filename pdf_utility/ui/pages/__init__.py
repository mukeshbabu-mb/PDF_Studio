from .convert import CompressPage, ExtractTextPage, ImagesToPdfPage, PdfToImagesPage
from .organize import MergePage, OrganizePage, RotatePage, SplitPage
from .secure import PageNumbersPage, ProtectPage, UnlockPage, WatermarkPage
from .viewer import ViewerPage

# Shown right under Home, outside the tool groups.
FEATURED = [ViewerPage]

# Sidebar groups, in display order.
TOOL_GROUPS = [
    ("Organize", [MergePage, SplitPage, OrganizePage, RotatePage]),
    ("Optimize & convert", [CompressPage, PdfToImagesPage, ImagesToPdfPage, ExtractTextPage]),
    ("Security & stamping", [ProtectPage, UnlockPage, WatermarkPage, PageNumbersPage]),
]

TOOLS = {page.key: page for _, pages in TOOL_GROUPS for page in pages}
TOOLS.update({page.key: page for page in FEATURED})
