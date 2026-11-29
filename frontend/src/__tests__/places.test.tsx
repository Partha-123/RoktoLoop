import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { MemoryRouter } from "react-router-dom";
import i18n from "../i18n";

const api = { get: vi.fn(), post: vi.fn(), put: vi.fn(), patch: vi.fn(), del: vi.fn() };
vi.mock("../lib/api", async (orig) => ({ ...(await orig<typeof import("../lib/api")>()), api }));
vi.mock("../lib/auth", () => ({ useAuth: () => ({ me: { id: "u" }, refresh: vi.fn(), setLang: vi.fn() }) }));
const { default: LocationPicker, choose, fromPlace, summary, slotIds, CustomPlace } = await import("../components/LocationPicker");
const { default: Profile } = await import("../pages/Profile");
const { ApiError } = await import("../lib/api");

const P = (level: string, name: string, up: object = {}) => ({ id: name, level, name_en: name, name_bn: `${name}-বাংলা`, parent_id: null, postcode: "", verification: "official", source: "bbs", division_id: null, district_id: null, upazila_id: null, city_corporation_id: null, path: [], ...up });
const dhaka = P("division", "Dhaka"), tangail = P("district", "Tangail"), sadar = P("upazila", "Sadar"), gala = P("union", "Gala"), dncc = P("city_corporation", "DNCC");
const full = { division: dhaka, district: tangail, upazila: sadar, union: gala, village: P("village", "V") };

beforeEach(async () => { Object.values(api).forEach((f) => f.mockReset()); await act(async () => { await i18n.changeLanguage("en"); }); });

describe("hierarchy", () => {
  it("changing a parent clears everything below it", () => {
    expect(Object.keys(choose(full, "division", P("division", "Khulna")))).toEqual(["division"]);
    expect(Object.keys(choose(full, "district", null))).toEqual(["division"]);
    expect(Object.keys(choose(full, "upazila", P("upazila", "Mirzapur")))).toEqual(["division", "district", "upazila"]);
    expect(choose(full, "union", null).village).toBeUndefined();
  });
  it("never keeps an upazila with a city, or a union with a municipality", () => {
    expect(choose(full, "city_corporation", dncc)).toEqual({ division: dhaka, district: tangail, city_corporation: dncc });
    expect(choose(full, "municipality", P("municipality", "M")).union).toBeUndefined();
  });
  it("a searched place fills its parents, and the summary reads from small to large", () => {
    const c = fromPlace({ ...gala, path: [sadar, tangail, dhaka] });
    expect(summary(c, "en")).toBe("Gala, Sadar, Tangail, Dhaka");
    expect(summary(c, "bn")).toContain("Gala-বাংলা");
    expect(slotIds(c)).toMatchObject({ union_id: "Gala", district_id: "Tangail", city_corporation_id: null });
  });
});

function Host({ start = {}, depth }: { start?: object; depth?: "area" }) {
  const [v, setV] = useState(start);
  return <MemoryRouter><LocationPicker value={v} onChange={setV} depth={depth} /></MemoryRouter>;
}
const server = (kids: Record<string, object>, items: object[] = []) => api.get.mockImplementation(async (u: string) =>
  u.startsWith("/api/locations/") ? { child_levels: kids[decodeURIComponent(u.split("/").pop()!)] ?? {} } : { items, has_more: false });

describe("LocationPicker", () => {
  it("shows a level only when its parent is chosen and it really exists there", async () => {
    server({ Tangail: { upazila: 12 }, Sadar: { union: 11, municipality: 1 } });
    render(<Host start={{ division: dhaka, district: tangail, upazila: sadar }} />);
    expect(await screen.findByLabelText("Union")).toBeInTheDocument();
    expect(screen.getByLabelText("Municipality (Pourashava)")).toBeInTheDocument();
    for (const l of ["Ward", "Thana", "Village", "City corporation"]) expect(screen.queryByLabelText(l)).toBeNull();
  });
  it("starts with only the division", () => {
    server({}); render(<Host />);
    expect(screen.getByLabelText("Division")).toBeInTheDocument();
    expect(screen.queryByLabelText("District")).toBeNull();
  });
  it("offers city corporation where the district has one", async () => {
    server({ Tangail: { upazila: 5, city_corporation: 2 } });
    render(<Host start={{ division: dhaka, district: tangail }} />);
    fireEvent.click(await screen.findByRole("button", { name: "City corporation" }));
    expect(screen.getByLabelText("City corporation")).toBeInTheDocument();
    expect(screen.queryByLabelText("Upazila")).toBeNull();
  });
  it("asks the server only for children of the chosen parent, and picks with the keyboard", async () => {
    server({ Tangail: { upazila: 2 } }, [sadar, P("upazila", "Mirzapur")]);
    render(<Host start={{ division: dhaka, district: tangail }} depth="area" />);
    const box = await screen.findByLabelText("Upazila");
    fireEvent.focus(box);
    await screen.findByRole("option", { name: "Mirzapur" });
    expect(api.get.mock.calls.map((c) => c[0])).toContain("/api/locations?level=upazila&limit=50&under=Tangail");
    fireEvent.keyDown(box, { key: "ArrowDown" }); fireEvent.keyDown(box, { key: "ArrowDown" }); fireEvent.keyDown(box, { key: "Enter" });
    expect(screen.getByText("Mirzapur, Tangail, Dhaka")).toBeInTheDocument();
  });
  it("says so when nothing is found or the server can't be reached", async () => {
    server({}, []); render(<Host />);
    fireEvent.focus(screen.getByLabelText("Division"));
    expect(await screen.findByText("Nothing found.")).toBeInTheDocument();
    api.get.mockRejectedValue(new ApiError(0, "NETWORK"));
    fireEvent.change(screen.getByRole("combobox", { name: "Division" }), { target: { value: "dha" } });
    expect(await screen.findByText(/Something went wrong/)).toBeInTheDocument();
  });
});

describe("typed-in place", () => {
  it("needs a district first, then is saved under the deepest chosen place and marked unverified", async () => {
    const on = vi.fn();
    const { rerender } = render(<MemoryRouter><CustomPlace value={null} parent={{}} onChange={on} /></MemoryRouter>);
    expect(screen.getByRole("button", { name: /Choose the district first/ })).toBeDisabled();
    rerender(<MemoryRouter><CustomPlace value={null} parent={{ division: dhaka, district: tangail, upazila: sadar, union: gala }} onChange={on} /></MemoryRouter>);
    fireEvent.click(screen.getByRole("button", { name: /Enter it manually/ }));
    fireEvent.change(screen.getByLabelText(/^Name/), { target: { value: "Char Notun" } });
    const c = { id: "c1", level: "village", name: "Char Notun", status: "pending", postcode: "", parent_id: "Gala", parent: null };
    api.post.mockResolvedValue(c);
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(on).toHaveBeenCalledWith(c));
    expect(api.post).toHaveBeenCalledWith("/api/locations/custom", { level: "village", name: "Char Notun", postcode: "", parent_id: "Gala" });
    rerender(<MemoryRouter><CustomPlace value={c} parent={{}} onChange={on} /></MemoryRouter>);
    expect(screen.getByText("Entered by you, not verified")).toBeInTheDocument();
  });
});

const profile = (x: object = {}) => ({ user: { full_name: "Rahim Uddin", phone: "01711111111", email: "r@test.bd" }, username: null, birth_date: null, gender: "", bio: "", has_photo: false, photo_version: 0, location: {}, places: {}, postcode: "", custom: null, show_photo: false, show_district: false, show_bio: false, donor: null, completion: { percent: 14, missing: ["photo", "district"] }, ...x });
const open = (at: string, p = profile()) => {
  api.get.mockImplementation(async (u: string) => (u === "/api/profile" ? p : { items: [], has_more: false, child_levels: {} }));
  render(<MemoryRouter initialEntries={[at]}><Profile /></MemoryRouter>);
};

describe("Profile", () => {
  it("shows the data, what is missing, and unknown values as not set", async () => {
    open("/profile", profile({ donor: { blood_group: "O-", last_donation: null, status: "paused", eligible: true, next_eligible_date: null, paused_until: null, loc_from_area: true } }));
    expect(await screen.findByText("Rahim Uddin")).toBeInTheDocument();
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "14");
    expect(screen.getByText(/photo, district/)).toBeInTheDocument();
    expect(screen.getByText("Temporarily unavailable")).toBeInTheDocument();
    expect(screen.getAllByText("Not set").length).toBeGreaterThan(1);
  });
  it("saves everything in one request and returns to the view", async () => {
    open("/profile#edit");
    fireEvent.change(await screen.findByLabelText(/Full name/), { target: { value: "Karim" } });
    api.put.mockResolvedValue(profile({ user: { full_name: "Karim", phone: "01711111111", email: "r@test.bd" } }));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Your profile is saved.")).toBeInTheDocument();
    expect(api.put).toHaveBeenCalledTimes(1);
    expect(api.put.mock.calls[0]).toEqual(["/api/profile", expect.objectContaining({ full_name: "Karim", donor: null, username: null, district_id: null, show_photo: false })]);
  });
  it.each([["Full name", " ", "Enter your full name."], ["Phone", "12", "Enter a Bangladeshi mobile"], ["Username", "a!", "3–20 small"]])("refuses a bad %s before sending", async (label, v, msg) => {
    open("/profile#edit");
    fireEvent.change(await screen.findByLabelText(new RegExp(`^${label}`)), { target: { value: v } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(screen.getAllByText(new RegExp(msg)).length).toBeGreaterThan(0);
    expect(api.put).not.toHaveBeenCalled();
  });
  it("a new donor must choose an upazila or city", async () => {
    open("/profile#edit");
    fireEvent.click(await screen.findByLabelText("O-"));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(screen.getAllByText(/choose your upazila or city/).length).toBeGreaterThan(0);
    expect(api.put).not.toHaveBeenCalled();
  });
  it("keeps the form and shows the reason when the server refuses", async () => {
    open("/profile#edit");
    fireEvent.change(await screen.findByLabelText(/^Username/), { target: { value: "taken_1" } });
    api.put.mockRejectedValue(new ApiError(409, "USERNAME_TAKEN"));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("That username is taken.")).toBeInTheDocument();
    expect(screen.getByLabelText(/^Username/)).toHaveValue("taken_1");
  });
  it("is fully translated", async () => {
    await act(async () => { await i18n.changeLanguage("bn"); });
    open("/profile#edit");
    expect(await screen.findByText("রক্তের তথ্য")).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/places:|common:|\b(level|errors|status|genders)\./);
  });
});
