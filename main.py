"""Start PDF Studio:  python main.py [file.pdf]"""

import sys

from pdf_utility.ui.app import run

if __name__ == "__main__":
    run(sys.argv[1:])
