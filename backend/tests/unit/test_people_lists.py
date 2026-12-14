from datetime import date, datetime

import pytest

from fortunex.modules.hr.domain import people

TEAMS = ["VANDANA", "AMIT", "RANI", "REEMA", "SAIFUR", "RUPA", "ARUN"]
HEAD = ["SL", "Employee Name", "Employment Status", "Employee ID", "Position", "Department", "Section"]
HEAD += ["Join Date", "Email Id", "Reporting Manager", "Reporting Emp. ID"]


def staff(no, name, mail="", manager=None, section="Rani Team"):
    joined = datetime(2020, 1, 5)  # noqa: DTZ001 (Excel dates have no time zone)
    return [1, name, "Permanent", no, "Merchandiser", "Merchandising", section, joined, mail, "X", manager]


def test_employees_are_read_below_any_title_rows():
    rows = [["Job Segment"], [None] * 11, HEAD, staff(200101, " Asha  Rao ", "Asha@FX.example ", 200100.0)]
    [line], problems = people.read_employees(rows)
    assert (line.employee_no, line.name, line.email) == ("200101", "Asha Rao", "asha@fx.example")
    assert (line.joined_on, line.manager_no, problems) == (date(2020, 1, 5), "200100", [])


def test_bad_rows_are_told_and_left_out():
    rows = [
        HEAD,
        staff(1, "One", "N/A"),
        staff(1, "Twin"),
        staff(None, "No ID"),
        staff(2, "Two", "two at fx"),
    ]
    lines, problems = people.read_employees(rows)
    assert [(e.employee_no, e.email) for e in lines] == [("1", ""), ("2", "")]
    assert [p.split(":")[0] for p in problems] == ["Row 3", "Row 4", "Row 5"]


def test_another_sheet_is_refused():
    with pytest.raises(people.ListUnreadable, match="employee database"):
        people.read_employees([["Role", "Team"], ["QC", "Quality"]])


def test_users_and_their_roles():
    head = ["Full Name *", "Email (Login ID) *", "Phone", "Role *"]
    rows = [
        head,
        ["A", "a@fx.example", None, "Sr. Manager  Product Development"],
        ["B", "b@fx.example", 1, "Chef"],
    ]
    lines, problems = people.read_users(rows)
    assert [u.role for u in lines] == ["PD_MANAGER", None]
    assert problems == ["Row 3: there is no role for the title 'Chef'."]


@pytest.mark.parametrize(
    ("section", "teams"),
    [
        ("Vandana Team", ["VANDANA"]),
        ("Saifur's Team & Amits Team", ["AMIT", "SAIFUR"]),
        ("Saifurs Team", ["SAIFUR"]),
        ("Amits's Team", ["AMIT"]),
        ("Corporate Division", []),
        ("", []),
    ],
)
def test_teams_of_a_section(section, teams):
    assert people.teams_of_section(section, TEAMS) == teams


def test_shared_addresses():
    rows = [
        people.EmployeeLine(i, str(i), "X", email=m)
        for i, m in enumerate(["q@x.y", "q@x.y", "", "", "a@x.y"])
    ]
    assert people.shared_addresses(rows) == {"q@x.y": 2}
