import { render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import i18n from "../i18n";
import { TEAM } from "../lib/team";

const auth: { me: unknown; meta: null; logout: () => void; setLang: () => void } = { me: null, meta: null, logout: vi.fn(), setLang: vi.fn() };
vi.mock("../lib/auth", () => ({ useAuth: () => auth }));
vi.mock("../lib/api", async (orig) => ({ ...(await orig<object>()), api: { get: vi.fn(async () => ({ unread: 3, items: [] })) } }));
const { About } = await import("../pages/Public");
const { default: Layout } = await import("../components/Layout");
const page = (me: unknown = null) => { auth.me = me; return render(<MemoryRouter><Layout><About /></Layout></MemoryRouter>); };
beforeEach(async () => { window.scrollTo = vi.fn() as never; await i18n.changeLanguage("en"); });

describe("Team section", () => {
  it("shows exactly the three members with their details and no student IDs", () => {
    const { container } = page();
    const sec = screen.getByRole("region", { name: "Meet Our Team" });
    expect(within(sec).getAllByRole("heading", { level: 3 }).map((h) => h.textContent)).toEqual(["Pabitro Chandra Shill", "Prachurjo Sarker Kabbya", "Partha Chandra Sarker"]);
    expect(within(sec).getAllByText("Daffodil International University")).toHaveLength(3);
    expect(within(sec).getAllByText("Software Engineering (Major in SQA)")).toHaveLength(3);
    expect(container.textContent).not.toMatch(/\d{3}-\d{2}-\d{3}/);
    expect(new Set(within(sec).getAllByRole("img").map((i) => i.getAttribute("src"))).size).toBe(3);
  });
  it("gives every member four working links of their own", () => {
    page();
    const links = within(screen.getByRole("region", { name: "Meet Our Team" })).getAllByRole("link");
    expect(links.map((l) => l.getAttribute("href"))).toEqual(TEAM.flatMap((m) => [m.socialLinks.github, m.socialLinks.linkedin, `mailto:${m.socialLinks.email}`, m.socialLinks.instagram]));
    expect(new Set(links.map((l) => l.getAttribute("href"))).size).toBe(12);
    for (const l of links) {
      expect(l).toHaveAccessibleName();
      if (l.getAttribute("href")!.startsWith("mailto:")) expect(l).not.toHaveAttribute("target");
      else { expect(l).toHaveAttribute("target", "_blank"); expect(l).toHaveAttribute("rel", "noopener noreferrer"); }
    }
  });
  it("hides an icon whose link is not set", () => {
    const old = TEAM[0].socialLinks.instagram; TEAM[0].socialLinks.instagram = "";
    try { page(); expect(screen.queryByRole("link", { name: /Shill: Instagram/ })).toBeNull(); } finally { TEAM[0].socialLinks.instagram = old; }
  });
  it("is in Bangla too", async () => { await i18n.changeLanguage("bn"); page(); expect(screen.getByRole("region", { name: "আমাদের দল" })).toBeInTheDocument(); });
});

describe("Header", () => {
  it("is there once, sticky, with logo, bell, Need blood and menu", async () => {
    page({ id: "u", role: "member" });
    const h = screen.getByRole("banner");
    expect(h.className).toContain("sticky");
    expect(within(h).getByRole("link", { name: "RoktoLoop home" })).toHaveAttribute("href", "/");
    expect(await within(h).findByRole("link", { name: "Notifications (3)" })).toHaveAttribute("href", "/notifications");
    expect(within(h).getByRole("link", { name: "Need blood" })).toHaveAttribute("href", "/requests/new");
    expect(within(h).getByRole("button", { name: "Options menu" })).toBeInTheDocument();
  });
  it("sends a signed-out visitor from the bell to login and back, without a made-up count", () => {
    page();
    const bell = within(screen.getByRole("banner")).getByRole("link", { name: "Notifications — Log in first" });
    expect(bell).toHaveAttribute("href", "/login?next=%2Fnotifications"); expect(bell.textContent).toBe("");
  });
});

describe("Footer", () => {
  it.each([["en", "© 2026 RoktoLoop — SQA student project, Daffodil International University."], ["bn", "© ২০২৬ রক্তলুপ — SQA ছাত্র প্রকল্প, ড্যাফোডিল ইন্টারন্যাশনাল ইউনিভার্সিটি।"]])("shows the copyright line in %s", async (lang, text) => {
    await i18n.changeLanguage(lang); page();
    const f = screen.getByRole("contentinfo");
    expect(within(f).getByText(text)).toBeInTheDocument();
    expect(f.textContent).not.toContain("SE-331");
    expect(within(f).getByText("ROKTOLOOP").closest("svg")).toHaveAttribute("aria-hidden", "true");
  });
});
