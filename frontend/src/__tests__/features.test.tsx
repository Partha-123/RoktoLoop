import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import i18n from "../i18n";
import { HospitalBadge, MilestoneBadge } from "../components/BadgeArt";

const get = vi.fn();
vi.mock("../lib/api", async (orig) => ({
  ...(await orig<typeof import("../lib/api")>()),
  api: { get: (...a: unknown[]) => get(...a), post: vi.fn(), patch: vi.fn(), put: vi.fn(), del: vi.fn() },
}));
vi.mock("../lib/auth", () => ({ useAuth: () => ({ me: { id: "u1", role: "member" }, meta: { rare_groups: ["O-"], products: [] } }) }));
const { EligibilityPanel, PoolsCard } = await import("../pages/Features");

const badge = { hospital_id: "h1", name_en: "Delta Hospital", name_bn: "ডেল্টা হাসপাতাল", count: 2, monogram: "D", hue: 200, accent_hue: 20, pattern: "rings", logo_url: null };

beforeEach(() => get.mockReset());

describe("badges", () => {
  it("hospital badge has an accessible name with the count, in English and Bangla", async () => {
    await i18n.changeLanguage("en");
    const { unmount } = render(<HospitalBadge b={badge} />);
    expect(screen.getByRole("img", { name: "Delta Hospital badge, 2 donations" })).toBeInTheDocument();
    expect(screen.getByText("D")).toBeInTheDocument();
    unmount();
    await i18n.changeLanguage("bn");
    render(<HospitalBadge b={badge} />);
    expect(screen.getByRole("img", { name: "ডেল্টা হাসপাতাল ব্যাজ, ২টি রক্তদান" })).toBeInTheDocument();
  });

  it("uses the permitted logo instead of the monogram when one is recorded", async () => {
    await i18n.changeLanguage("en");
    const { container } = render(<HospitalBadge b={{ ...badge, logo_url: "https://example.org/l.png" }} />);
    expect(container.querySelector("image")?.getAttribute("href")).toBe("https://example.org/l.png");
    expect(screen.queryByText("D")).not.toBeInTheDocument();
  });

  it("locked milestone is announced as locked", async () => {
    await i18n.changeLanguage("en");
    render(<MilestoneBadge name="Three lives" threshold={3} earned={false} icon="drop" />);
    expect(screen.getByRole("img", { name: "Three lives badge (Locked)" })).toBeInTheDocument();
  });
});

describe("eligibility panel", () => {
  const data = {
    remind_when_eligible: false,
    products: [
      { product: "whole_blood", name_en: "Whole blood", name_bn: "সম্পূর্ণ রক্ত", opted_in: true, eligible: false, next_eligible: "2027-02-27", days_left: 90, receiving_alerts: false },
      { product: "platelets", name_en: "Platelets", name_bn: "প্লাটিলেট", opted_in: true, eligible: true, next_eligible: null, days_left: 0, receiving_alerts: true },
    ],
  };
  it("shows the next date, days left and why requests are paused (Bangla digits)", async () => {
    await i18n.changeLanguage("bn");
    get.mockResolvedValue(data);
    render(<MemoryRouter><EligibilityPanel /></MemoryRouter>);
    await waitFor(() => expect(screen.getByText(/৯০ দিন বাকি/)).toBeInTheDocument());
    expect(screen.getByText(/পরবর্তী: ২৭ \S+ ২০২৭ \(৯০ দিন বাকি\)/)).toBeInTheDocument();
    expect(screen.getByText(/সম্পূর্ণ রক্ত-এর কোনো অনুরোধ আপনার কাছে যাবে না/)).toBeInTheDocument();
    expect(screen.getByText("এখন দিতে পারবেন")).toBeInTheDocument();
  });
  it("English: eligible for platelets but waiting for whole blood", async () => {
    await i18n.changeLanguage("en");
    get.mockResolvedValue(data);
    render(<MemoryRouter><EligibilityPanel /></MemoryRouter>);
    await waitFor(() => expect(screen.getByText(/90 days left/)).toBeInTheDocument());
    expect(screen.getByText("You can donate now")).toBeInTheDocument();
  });
});

describe("pools card", () => {
  it("shows only alias, hospital, group and dates (no diagnosis)", async () => {
    await i18n.changeLanguage("en");
    get.mockResolvedValue([{ plan_id: "p1", patient: "Rafi", blood_group: "B+", units: 1, product_en: "Whole blood", product_bn: "সম্পূর্ণ রক্ত",
      hospital: { id: "h", name_en: "Enam Medical", name_bn: "" }, my_status: "active", paused_until: null, next_due: ["2026-12-20"], current_cycle: null }]);
    const { container } = render(<MemoryRouter><PoolsCard /></MemoryRouter>);
    await waitFor(() => expect(screen.getByText(/Rafi/)).toBeInTheDocument());
    expect(container.textContent).not.toMatch(/thalass/i);
    expect(screen.getByText(/Next: 20 December 2026/)).toBeInTheDocument();
  });
});
