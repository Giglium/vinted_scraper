"""
log utils
"""


def assert_no_logs(func, test, level, *args, **kwargs):
    """
    Executes the given function within UnitTest.assertNoLogs

    :param func: A callable (function) to execute.
    :param test: The test case instance, which has self.assertNoLogs.
    :param level: The log level to use.
    :param args: Positional arguments for func.
    :param kwargs: Keyword arguments for func.
    """
    with test.assertNoLogs(level=level):
        func(*args, **kwargs)
