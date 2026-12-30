"""Nuitka 打包入口：以脚本方式启动 rpa_executor 包。"""

import multiprocessing
import sys

from rpa_executor.__main__ import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())