import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import i18n from "../i18n";
import { ApiError } from "../lib/api";
import type { Progress } from "../lib/types";

const post = vi.fn();
vi.mock("../lib/api", async (orig) => ({ ...(await orig<typeof import("../lib/api")>()), api: { post: (...a: unknown[]) => post(...a) } }));
vi.mock("../lib/auth", () => ({
  useAuth: () => ({ me: { id: "u1", role: "member", donor: { blood_group: "A+" } }, meta: { max_units_per_contribution: 2 } }),
}));
// Import after the mocks are registered.
const { default: ContributionPanel } = await import("../components/ContributionPanel");

const viewer = { is_requester: false, can_contribute: true, reason: null, can_verify: false, alert_id: null, contribution: null };
const progress = (p: Partial<Progress>): Progress => ({
  required: 6, confirmed: 2, pending: 1, completed: 0, remaining: 4, open_capacity: 3, active_donors: 2,
  status: "partially_fulfilled", ...p,
});
const renderPanel = (p: Progress, onChange = vi.fn()) =>
  render(<MemoryRouter><ContributionPanel requestId="r1" progress={p} viewer={viewer} onChange={onChange} /></MemoryRouter>);

beforeEach(async () => { post.mockReset(); await i18n.changeLanguage("en"); });

describe("ContributionPanel", () => {
  it("shows needed / confirmed / remaining and both bag choices", () => {
    renderPanel(progress({}));
    expect(screen.getByText("6")).toBeInTheDocument();
    expect(screen.getByText("4")).toBeInTheDocument();
    expect(screen.getByText("1 bag (myself)")).toBeInTheDocument();
    expect(screen.getByText(/2 bags \(myself/)).toBeInTheDocument();
  });

  it("offers only 1 bag when only one bag of capacity is open", () => {
    renderPanel(progress({ confirmed: 5, pending: 0, remaining: 1, open_capacity: 1 }));
    expect(screen.getByText("1 bag (myself)")).toBeInTheDocument();
    expect(screen.queryByText(/2 bags \(myself/)).not.toBeInTheDocument();
    expect(screen.getByText("This will cover all remaining bags.")).toBeInTheDocument();
  });

  it("sends the chosen number of bags", async () => {
    post.mockResolvedValue({});
    const onChange = vi.fn();
    renderPanel(progress({}), onChange);
    fireEvent.click(screen.getByText(/2 bags \(myself/));
    fireEvent.click(screen.getByRole("button", { name: "Confirm my contribution" }));
    await waitFor(() => expect(onChange).toHaveBeenCalled());
    expect(post).toHaveBeenCalledWith("/api/requests/r1/contributions", { units: 2, allow_adjust: false });
  });

  it("when another donor took the bags first, offers to commit what is left", async () => {
    post.mockRejectedValueOnce(new ApiError(409, "CONTRIB_EXCEEDS_REMAINING", { available: 1 }));
    renderPanel(progress({}));
    fireEvent.click(screen.getByText(/2 bags \(myself/));
    fireEvent.click(screen.getByRole("button", { name: "Confirm my contribution" }));
    expect(await screen.findByText(/Only 1 bag\(s\) are left/)).toBeInTheDocument();
    post.mockResolvedValueOnce({});
    fireEvent.click(screen.getByRole("button", { name: "Yes, commit 1" }));
    await waitFor(() => expect(post).toHaveBeenLastCalledWith("/api/requests/r1/contributions", { units: 1, allow_adjust: true }));
  });

  it("renders in Bangla with Bangla digits", async () => {
    await i18n.changeLanguage("bn");
    renderPanel(progress({}));
    expect(screen.getByText("৬")).toBeInTheDocument();
    expect(screen.getByText("১ ব্যাগ (আমি নিজে)")).toBeInTheDocument();
  });
});
