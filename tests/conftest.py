"""pytest でも、``python tests/test_xxx.py`` と同じく外部 API の鍵を空にしてから集める（tests/_runner.py）。"""

from _runner import go_offline

go_offline()
