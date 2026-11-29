import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import i18n from "../i18n";

const auth = { me: null as unknown, logout: vi.fn(), setLang: vi.fn() };
vi.mock("../lib/auth", () => ({ useAuth: () => auth }));
const { OptionsMenu, isCurrent } = await import("../components/OptionsMenu");

const Where = () => { const l = useLocation(); return <output>{l.pathname + l.search + l.hash}</output>; };
const setup = (at = "/", unread = 0) => {
  render(<MemoryRouter initialEntries={[at]}><OptionsMenu unread={unread} /><p>outside</p><Where /></MemoryRouter>);
  return screen.getByRole("button", { name: "Options menu" });
};
const menu = () => screen.queryByRole("dialog", { name: "Options menu" });
const where = () => screen.getByRole("status").textContent;
const member = { id: "u", role: "member", is_donor: true };

beforeEach(async () => { auth.me = member; auth.logout.mockReset(); await i18n.changeLanguage("en"); });

describe("OptionsMenu", () => {
  it("opens and closes with the icon", () => {
    const b = setup();
    expect(b).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(b); expect(menu()).toBeInTheDocument(); expect(b).toHaveAttribute("aria-expanded", "true");
    expect(menu()).toHaveFocus();
    fireEvent.click(b); expect(menu()).toBeNull();
  });
  it("closes with Escape (focus returns), outside click and Close menu", () => {
    const b = setup();
    fireEvent.click(b); fireEvent.keyDown(document, { key: "Escape" }); expect(menu()).toBeNull(); expect(b).toHaveFocus();
    fireEvent.click(b); fireEvent.pointerDown(screen.getByText("outside")); expect(menu()).toBeNull();
    fireEvent.click(b); fireEvent.pointerDown(menu()!); expect(menu()).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Close menu" })); expect(menu()).toBeNull();
  });
  it.each([
    ["Home", "/"], ["Find donors", "/find-donors"], ["Blood requests", "/requests"], ["Hospitals", "/hospitals"], ["Donor profile", "/donor/profile"],
    ["My profile & dashboard", "/dashboard"], ["Edit profile", "/settings#account"], ["Settings", "/settings"], ["Privacy & location", "/settings#privacy"],
    ["Notifications", "/notifications"], ["My blood requests", "/dashboard#requests"],
    ["Help & support", "/contact"], ["How it works", "/how-it-works"], ["Donation info", "/donate-info"], ["About RoktoLoop", "/about"],
  ])("%s goes to %s and closes the menu", (name, to) => {
    fireEvent.click(setup("/faq"));
    fireEvent.click(screen.getByRole("link", { name }));
    expect(where()).toBe(to); expect(menu()).toBeNull();
  });
  it("sends signed-out visitors to login and back, and offers no log out or admin", () => {
    auth.me = null;
    fireEvent.click(setup());
    expect(screen.queryByRole("button", { name: "Log out" })).toBeNull();
    expect(screen.queryByRole("link", { name: "Admin" })).toBeNull();
    fireEvent.click(screen.getByRole("link", { name: /Privacy & location/ }));
    expect(where()).toBe("/login?next=%2Fsettings%23privacy");
  });
  it("shows Admin only to admins and volunteers", () => {
    fireEvent.click(setup()); expect(screen.queryByRole("link", { name: "Admin" })).toBeNull();
    cleanup(); auth.me = { ...member, role: "admin" };
    fireEvent.click(setup()); expect(screen.getByRole("link", { name: "Admin" })).toHaveAttribute("href", "/admin");
  });
  it("logs out, and reports a failed log out instead of pretending", async () => {
    auth.logout.mockRejectedValueOnce(new Error("offline")); const b = setup("/about");
    fireEvent.click(b);
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Log out" })); });
    expect(screen.getByRole("alert")).toBeInTheDocument(); expect(where()).toBe("/about");
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Log out" })); });
    expect(menu()).toBeNull(); expect(where()).toBe("/");
  });
  it("shows the real unread count, and none when there is nothing unread", () => {
    fireEvent.click(setup("/", 3));
    expect(within(screen.getByRole("link", { name: /Notifications/ })).getByLabelText("3 unread")).toBeInTheDocument();
    cleanup();
    fireEvent.click(setup("/", 0)); expect(screen.queryByLabelText(/unread/)).toBeNull();
  });
  it("arrow keys, Home, End and Tab stay inside the menu", () => {
    fireEvent.click(setup("/faq"));
    const k = (key: string, shiftKey = false) => fireEvent.keyDown(document.activeElement!, { key, shiftKey });
    k("ArrowDown"); expect(screen.getByRole("link", { name: "Home" })).toHaveFocus();
    k("ArrowDown"); expect(screen.getByRole("link", { name: "Find donors" })).toHaveFocus();
    k("End"); expect(screen.getByRole("button", { name: "Close menu" })).toHaveFocus();
    k("Tab"); expect(screen.getByRole("link", { name: "Home" })).toHaveFocus();
    k("Tab", true); expect(screen.getByRole("button", { name: "Close menu" })).toHaveFocus();
    k("Home"); expect(screen.getByRole("link", { name: "Home" })).toHaveFocus();
  });
  it("marks exactly one current item, section links included", () => {
    expect(isCurrent("/settings", "/settings", "")).toBe(true);
    expect(isCurrent("/settings", "/settings", "#account")).toBe(false);
    expect(isCurrent("/settings#account", "/settings", "#account")).toBe(true);
    expect(isCurrent("/requests", "/requests/abc", "")).toBe(true);
    expect(isCurrent("/", "/about", "")).toBe(false);
    fireEvent.click(setup("/dashboard#requests"));
    const cur = screen.getAllByRole("link").filter((a) => a.getAttribute("aria-current"));
    expect(cur.map((a) => a.textContent)).toEqual(["My blood requests"]);
  });
  it("is fully translated in Bangla", async () => {
    await act(async () => { await i18n.changeLanguage("bn"); });
    render(<MemoryRouter><OptionsMenu unread={12} /></MemoryRouter>);
    fireEvent.click(screen.getByRole("button", { name: "অপশন মেনু" }));
    expect(screen.getByText("১২")).toBeInTheDocument();
    for (const a of screen.getAllByRole("link")) expect(a.textContent).not.toMatch(/[A-Za-z]/);
  });
});
