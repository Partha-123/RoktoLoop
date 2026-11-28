import { render, screen } from "@testing-library/react";
import "../i18n";
import { BagProgress } from "../components/ui";

describe("BagProgress", () => {
  it("separates confirmed and pending", () => {
    render(<BagProgress required={6} confirmed={3} pending={1} lang="en" />);
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "3");
    expect(screen.getByText(/3 confirmed/)).toBeInTheDocument();
    expect(screen.getByText(/1 pending/)).toBeInTheDocument();
    expect(screen.getByText(/3 still needed/)).toBeInTheDocument();
  });
  it("renders Bangla digits", () => {
    render(<BagProgress required={6} confirmed={4} pending={0} lang="bn" />);
    expect(screen.getByText(/৪ নিশ্চিত/)).toBeInTheDocument();
  });
});
