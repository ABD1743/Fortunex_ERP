import { ThemeProvider } from "@mui/material";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { theme } from "@/design-system/theme";

import { DecisionDialog } from "./DecisionDialog";

function open(action: "approve" | "reject" | "return", onConfirm = vi.fn()) {
  render(
    <ThemeProvider theme={theme}>
      <DecisionDialog action={action} busy={false} error={null} onCancel={vi.fn()} onConfirm={onConfirm} />
    </ThemeProvider>,
  );
  return onConfirm;
}

describe("DecisionDialog", () => {
  it("requires a reason to reject", () => {
    const onConfirm = open("reject");
    const confirm = screen.getByRole("button", { name: "Reject" });
    expect(confirm).toBeDisabled();
    fireEvent.change(screen.getByLabelText(/Reason/), { target: { value: "  CM too high  " } });
    expect(confirm).toBeEnabled();
    fireEvent.click(confirm);
    expect(onConfirm).toHaveBeenCalledWith("CM too high");
  });

  it("allows approving without a remark", () => {
    const onConfirm = open("approve");
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    expect(onConfirm).toHaveBeenCalledWith("");
  });

  it("explains what returning does", () => {
    open("return");
    expect(screen.getByText(/goes back to the submitter/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Return" })).toBeDisabled();
  });
});
