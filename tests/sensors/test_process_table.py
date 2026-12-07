"""Tests of process_table: the decoding of Windows' process table and the CPU shares.

The tables are built by hand with the 64-bit layout, at a made-up address, so the
tests run anywhere (no Windows call is made).
"""

import struct
import unittest

from dashboard.sensors import process_table as table

BASE = 0x10000  # the made-up address where the buffer "lies"


def build(entries):
    """A process table holding `entries` of (pid, create, name, user, kernel, working set).

    Each entry is followed by its name in UTF-16, the way Windows lays them out; a
    name of None is left without a pointer (the Idle and System processes).
    """
    chunks = []
    for pid, create, name, user, kernel, working_set in entries:
        encoded = name.encode("utf-16-le") if name is not None else b""
        size = table.ENTRY_SIZE + len(encoded)
        size += -size % 8  # entries are aligned on 8 bytes
        chunks.append((size, pid, create, encoded, user, kernel, working_set))
    buffer = bytearray(sum(chunk[0] for chunk in chunks))
    offset = 0
    for index, (size, pid, create, encoded, user, kernel, working_set) in enumerate(chunks):
        following = 0 if index == len(chunks) - 1 else size
        struct.pack_into("<I", buffer, offset + table.NEXT_ENTRY, following)
        struct.pack_into("<qqq", buffer, offset + table.CREATE_TIME, create, user, kernel)
        struct.pack_into("<H", buffer, offset + table.NAME_LENGTH, len(encoded))
        pointer = BASE + offset + table.ENTRY_SIZE if encoded else 0
        struct.pack_into("<Q", buffer, offset + table.NAME_POINTER, pointer)
        struct.pack_into("<Q", buffer, offset + table.PROCESS_ID, pid)
        struct.pack_into("<Q", buffer, offset + table.WORKING_SET, working_set)
        buffer[offset + table.ENTRY_SIZE:offset + table.ENTRY_SIZE + len(encoded)] = encoded
        offset += size
    return bytes(buffer)


class ParseTest(unittest.TestCase):
    """parse(): every entry of the table, with its name, CPU time and memory."""

    def test_every_entry_is_read(self):
        """The entries are followed through their offsets, up to the last one."""
        buffer = build([(10, 1, "chrome.exe", 300, 200, 4096),
                        (20, 2, "game.exe", 7, 3, 8192)])
        self.assertEqual(table.parse(buffer, BASE),
                         [(10, 1, "chrome.exe", 500, 4096), (20, 2, "game.exe", 10, 8192)])

    def test_unnamed_processes_get_their_usual_names(self):
        """Idle and System have no image name in the table."""
        buffer = build([(0, 0, None, 0, 0, 0), (4, 0, None, 0, 0, 0), (99, 0, None, 0, 0, 0)])
        names = [entry[2] for entry in table.parse(buffer, BASE)]
        self.assertEqual(names, ["System Idle Process", "System", "?"])

    def test_a_name_pointing_outside_the_buffer_is_not_read(self):
        """A pointer that does not fall inside the table is treated as no name."""
        buffer = build([(10, 1, "chrome.exe", 0, 0, 0)])
        self.assertEqual(table.parse(buffer, BASE + 10_000)[0][2], "?")

    def test_an_empty_or_truncated_buffer_gives_nothing(self):
        """Fewer bytes than one entry: no process, and no error."""
        self.assertEqual(table.parse(b"", BASE), [])
        self.assertEqual(table.parse(bytes(table.ENTRY_SIZE - 1), BASE), [])


class CpuSharesTest(unittest.TestCase):
    """CpuShares: CPU times turned into shares of the whole machine between two calls."""

    def setUp(self):
        """Four cores, and a clock the test moves by hand."""
        self.now = 100.0
        self.shares = table.CpuShares(4, clock=lambda: self.now)

    def test_the_first_call_gives_zero(self):
        """Nothing to compare with yet; the name loses its .exe and the memory is kept."""
        self.assertEqual(self.shares.shares([(10, 1, "a.exe", 5_000_000, 64)]),
                         [("a", 0.0, 64)])

    def test_the_share_is_of_all_the_cores(self):
        """One full core out of four for two seconds is 25 %."""
        self.shares.shares([(10, 1, "a.exe", 0, 0)])
        self.now += 2
        busy = 2 * table.TICKS_PER_SECOND  # two seconds of one core
        self.assertEqual(self.shares.shares([(10, 1, "a.exe", busy, 0)]), [("a", 25.0, 0)])

    def test_a_reused_process_id_starts_again_from_zero(self):
        """A new process that gets an old id does not inherit the old one's times."""
        self.shares.shares([(10, 1, "old.exe", 0, 0)])
        self.now += 1
        self.assertEqual(self.shares.shares([(10, 2, "new.exe", 9_000_000, 0)])[0][1], 0.0)

    def test_a_counter_that_goes_back_gives_zero(self):
        """A bad reading never gives a negative share."""
        self.shares.shares([(10, 1, "a", 5_000_000, 0)])
        self.now += 1
        self.assertEqual(self.shares.shares([(10, 1, "a", 1_000_000, 0)])[0][1], 0.0)

    def test_no_time_passed_gives_zero(self):
        """Two calls at the same instant cannot measure anything."""
        self.shares.shares([(10, 1, "a", 0, 0)])
        self.assertEqual(self.shares.shares([(10, 1, "a", 9_000_000, 0)])[0][1], 0.0)

    def test_no_core_count_counts_as_one(self):
        """psutil may not know the number of cores."""
        self.assertEqual(table.CpuShares(0).cores, 1)


if __name__ == "__main__":
    unittest.main()
