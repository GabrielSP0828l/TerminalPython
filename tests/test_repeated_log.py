import logging
import unittest

from app247_terminal.services.repeated_log import RepeatedLog


class RepeatedLogTest(unittest.TestCase):
    def test_same_failure_logs_once_until_success(self):
        logger = logging.getLogger("test.repeated")
        log = RepeatedLog(logger)
        with self.assertLogs(logger, "DEBUG") as logs:
            log.log("AUTH_401", logging.ERROR, "falhou %s", 1)
            log.log("AUTH_401", logging.ERROR, "falhou %s", 2)
            log.log("HTTP_500", logging.ERROR, "outra %s", 3)
            log.reset()
            log.log("HTTP_500", logging.ERROR, "outra %s", 4)

        self.assertEqual(
            ["ERROR:test.repeated:falhou 1", "DEBUG:test.repeated:falhou 2",
             "ERROR:test.repeated:outra 3", "ERROR:test.repeated:outra 4"],
            logs.output,
        )


if __name__ == "__main__":
    unittest.main()
