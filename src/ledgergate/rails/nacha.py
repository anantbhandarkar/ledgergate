"""Write and parse NACHA (ACH) fixed-width files.

Every record is 94 characters. Record types: 1 file header, 5 batch header, 6 entry detail,
7 addenda (05 payment info, 99 return), 8 batch control, 9 file control. The file is padded
with lines of '9' to a multiple of 10 records (blocking factor 10).

Use test routing numbers only (for example 231380104, 121042882) and fictitious account numbers.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime

RECORD_LEN = 94
BLOCKING = 10


class NachaError(ValueError):
    pass


@dataclass
class Addenda:
    """Type 05: payment-related information (80 characters)."""

    info: str


@dataclass
class ReturnAddenda:
    """Type 99: the RDFI returns an entry. Its trace is the return entry's trace."""

    return_code: str
    original_trace: str
    original_rdfi: str          # 8 digits
    info: str = ""
    date_of_death: str = ""


@dataclass
class Entry:
    transaction_code: str       # 22 checking credit, 27 checking debit, 21/26 returns
    routing: str                # 9 digits, RDFI routing incl. check digit
    account: str                # DFI account number, up to 17
    amount_cents: int
    individual_id: str
    individual_name: str
    trace_number: str           # 15 digits: ODFI (8) + sequence (7)
    addenda: list[Addenda | ReturnAddenda] = field(default_factory=list)
    discretionary: str = ""


@dataclass
class Batch:
    company_name: str
    company_id: str
    sec_code: str
    entry_description: str
    effective_date: date
    odfi: str                   # 8 digits
    batch_number: int
    entries: list[Entry] = field(default_factory=list)
    company_discretionary: str = ""

    @property
    def service_class_code(self) -> str:
        kinds = {is_debit(e.transaction_code) for e in self.entries}
        return "225" if kinds == {True} else "220" if kinds == {False} else "200"


@dataclass
class NachaFile:
    destination: str            # 9-digit routing of the receiving point
    origin: str                 # 9-digit routing of the sender
    destination_name: str
    origin_name: str
    created: datetime
    batches: list[Batch] = field(default_factory=list)
    file_id_modifier: str = "A"
    reference_code: str = ""


# ---- helpers -----------------------------------------------------------------------------

def is_debit(transaction_code: str) -> bool:
    """Second digit 5-9 is a debit (27, 26, 28, 37 ...); 1-4 is a credit."""
    return transaction_code[1] in "56789"


def check_digit(routing8: str) -> str:
    if len(routing8) != 8 or not routing8.isdigit():
        raise NachaError(f"routing prefix must be 8 digits: {routing8!r}")
    total = sum(int(d) * w for d, w in zip(routing8, (3, 7, 1) * 3))
    return str((10 - total % 10) % 10)


def valid_routing(routing: str) -> bool:
    return len(routing) == 9 and routing.isdigit() and check_digit(routing[:8]) == routing[8]


def _a(value: str, n: int) -> str:
    """Alphanumeric: left-justified, space-filled."""
    value = str(value)
    if len(value) > n:
        raise NachaError(f"{value!r} is longer than {n}")
    return value.ljust(n)


def _n(value: int, n: int) -> str:
    """Numeric: right-justified, zero-filled."""
    s = str(int(value))
    if int(value) < 0 or len(s) > n:
        raise NachaError(f"{value} does not fit {n} digits")
    return s.zfill(n)


def _digits(value: str, n: int) -> str:
    if len(value) != n or not value.isdigit():
        raise NachaError(f"{value!r} must be {n} digits")
    return value


def entry_hash(entries: list[Entry]) -> int:
    return sum(int(e.routing[:8]) for e in entries) % 10**10


# ---- writer ------------------------------------------------------------------------------

def _entry_lines(e: Entry) -> list[str]:
    if not valid_routing(e.routing):
        raise NachaError(f"bad routing number {e.routing}")
    lines = ["6" + _digits(e.transaction_code, 2) + e.routing[:8] + e.routing[8] + _a(e.account, 17)
             + _n(e.amount_cents, 10) + _a(e.individual_id, 15) + _a(e.individual_name, 22)
             + _a(e.discretionary, 2) + ("1" if e.addenda else "0") + _digits(e.trace_number, 15)]
    for seq, ad in enumerate(e.addenda, start=1):
        if isinstance(ad, ReturnAddenda):
            lines.append("799" + _a(ad.return_code, 3) + _digits(ad.original_trace, 15)
                         + _a(ad.date_of_death, 6) + _digits(ad.original_rdfi, 8) + _a(ad.info, 44)
                         + e.trace_number)
        else:
            lines.append("705" + _a(ad.info, 80) + _n(seq, 4) + e.trace_number[-7:])
    return lines


def _totals(entries: list[Entry]) -> tuple[int, int]:
    debit = sum(e.amount_cents for e in entries if is_debit(e.transaction_code))
    credit = sum(e.amount_cents for e in entries if not is_debit(e.transaction_code))
    return debit, credit


def write(f: NachaFile) -> str:
    lines = ["101" + " " + _digits(f.destination, 9) + " " + _digits(f.origin, 9)
             + f.created.strftime("%y%m%d%H%M") + _a(f.file_id_modifier, 1) + "094" + "10" + "1"
             + _a(f.destination_name, 23) + _a(f.origin_name, 23) + _a(f.reference_code, 8)]
    all_entries: list[Entry] = []
    addenda_total = 0
    for b in f.batches:
        sc = b.service_class_code
        lines.append("5" + sc + _a(b.company_name, 16) + _a(b.company_discretionary, 20) + _a(b.company_id, 10)
                     + _a(b.sec_code, 3) + _a(b.entry_description, 10) + " " * 6
                     + b.effective_date.strftime("%y%m%d") + "   " + "1" + _digits(b.odfi, 8)
                     + _n(b.batch_number, 7))
        for e in b.entries:
            if e.trace_number[:8] != b.odfi:
                raise NachaError(f"trace {e.trace_number} does not start with ODFI {b.odfi}")
            lines += _entry_lines(e)
        n_addenda = sum(len(e.addenda) for e in b.entries)
        debit, credit = _totals(b.entries)
        lines.append("8" + sc + _n(len(b.entries) + n_addenda, 6) + _n(entry_hash(b.entries), 10)
                     + _n(debit, 12) + _n(credit, 12) + _a(b.company_id, 10) + " " * 19 + " " * 6
                     + b.odfi + _n(b.batch_number, 7))
        all_entries += b.entries
        addenda_total += n_addenda
    records = len(lines) + 1
    blocks = -(-records // BLOCKING)
    debit, credit = _totals(all_entries)
    lines.append("9" + _n(len(f.batches), 6) + _n(blocks, 6) + _n(len(all_entries) + addenda_total, 8)
                 + _n(entry_hash(all_entries), 10) + _n(debit, 12) + _n(credit, 12) + " " * 39)
    lines += ["9" * RECORD_LEN] * (blocks * BLOCKING - records)
    for line in lines:
        assert len(line) == RECORD_LEN, (len(line), line)
    return "\n".join(lines)


# ---- parser ------------------------------------------------------------------------------

def parse(text: str) -> NachaFile:
    """Parse a file and check every length, count, hash and total. Raises NachaError."""
    lines = [ln for ln in text.replace("\r\n", "\n").split("\n") if ln != ""]
    for i, ln in enumerate(lines, 1):
        if len(ln) != RECORD_LEN:
            raise NachaError(f"line {i} has {len(ln)} characters, not 94")
    if len(lines) % BLOCKING:
        raise NachaError("file is not padded to a multiple of 10 records")
    if not lines or lines[0][0] != "1":
        raise NachaError("missing file header")
    h = lines[0]
    f = NachaFile(destination=h[4:13], origin=h[14:23], destination_name=h[40:63].rstrip(),
                  origin_name=h[63:86].rstrip(), created=datetime.strptime(h[23:33], "%y%m%d%H%M"),
                  file_id_modifier=h[33], reference_code=h[86:94].rstrip())
    batch: Batch | None = None
    entry: Entry | None = None
    file_control = None
    indicators: dict[int, str] = {}
    for i, ln in enumerate(lines[1:], 2):
        t = ln[0]
        if t == "5":
            batch = Batch(company_name=ln[4:20].rstrip(), company_discretionary=ln[20:40].rstrip(),
                          company_id=ln[40:50].rstrip(), sec_code=ln[50:53].rstrip(),
                          entry_description=ln[53:63].rstrip(),
                          effective_date=datetime.strptime(ln[69:75], "%y%m%d").date(),
                          odfi=ln[79:87], batch_number=int(ln[87:94]))
            header_sc = ln[1:4]
        elif t == "6":
            if batch is None:
                raise NachaError(f"line {i}: entry outside a batch")
            entry = Entry(transaction_code=ln[1:3], routing=ln[3:12], account=ln[12:29].rstrip(),
                          amount_cents=int(ln[29:39]), individual_id=ln[39:54].rstrip(),
                          individual_name=ln[54:76].rstrip(), discretionary=ln[76:78].rstrip(),
                          trace_number=ln[79:94])
            indicators[id(entry)] = ln[78]
            batch.entries.append(entry)
        elif t == "7":
            if entry is None:
                raise NachaError(f"line {i}: addenda without an entry")
            if ln[1:3] == "99":
                entry.addenda.append(ReturnAddenda(return_code=ln[3:6].rstrip(), original_trace=ln[6:21],
                                                   date_of_death=ln[21:27].rstrip(), original_rdfi=ln[27:35],
                                                   info=ln[35:79].rstrip()))
            elif ln[1:3] == "05":
                entry.addenda.append(Addenda(info=ln[3:83].rstrip()))
            else:
                raise NachaError(f"line {i}: unsupported addenda type {ln[1:3]}")
        elif t == "8":
            if batch is None:
                raise NachaError(f"line {i}: batch control without a batch")
            _check_batch(batch, header_sc, ln, i)
            f.batches.append(batch)
            batch, entry = None, None
        elif t == "9":
            if file_control is None:
                file_control = ln
            elif ln != "9" * RECORD_LEN:
                raise NachaError(f"line {i}: unexpected record after file control")
        else:
            raise NachaError(f"line {i}: unknown record type {t!r}")
    if batch is not None or file_control is None:
        raise NachaError("file is truncated")
    _check_file(f, file_control, len(lines))
    for b in f.batches:
        for e in b.entries:
            if (indicators[id(e)] == "1") != bool(e.addenda):
                raise NachaError(f"entry {e.trace_number}: addenda indicator does not match")
    return f


def _check_batch(b: Batch, header_sc: str, ln: str, i: int) -> None:
    debit, credit = _totals(b.entries)
    n = len(b.entries) + sum(len(e.addenda) for e in b.entries)
    want = {"service class": (ln[1:4], header_sc), "count": (int(ln[4:10]), n),
            "entry hash": (int(ln[10:20]), entry_hash(b.entries)), "debits": (int(ln[20:32]), debit),
            "credits": (int(ln[32:44]), credit), "batch number": (int(ln[87:94]), b.batch_number)}
    for name, (got, exp) in want.items():
        if got != exp:
            raise NachaError(f"line {i}: batch control {name} is {got}, expected {exp}")


def _check_file(f: NachaFile, ln: str, n_lines: int) -> None:
    entries = [e for b in f.batches for e in b.entries]
    debit, credit = _totals(entries)
    n = len(entries) + sum(len(e.addenda) for e in entries)
    want = {"batch count": (int(ln[1:7]), len(f.batches)), "block count": (int(ln[7:13]), n_lines // BLOCKING),
            "count": (int(ln[13:21]), n), "entry hash": (int(ln[21:31]), entry_hash(entries)),
            "debits": (int(ln[31:43]), debit), "credits": (int(ln[43:55]), credit)}
    for name, (got, exp) in want.items():
        if got != exp:
            raise NachaError(f"file control {name} is {got}, expected {exp}")
