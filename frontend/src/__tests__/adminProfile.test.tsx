import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import i18n from "../i18n";

const api = { get: vi.fn(), post: vi.fn(), put: vi.fn(), patch: vi.fn(), del: vi.fn() };
vi.mock("../lib/api", async (orig) => ({ ...(await orig<typeof import("../lib/api")>()), api }));
vi.mock("../lib/auth", () => ({ useAuth: () => ({ me: { id: "boss", role: "admin" }, refresh: vi.fn() }) }));
const { AdminProfile } = await import("../pages/Profile");
const { AdminUsers } = await import("../pages/admin/Admin");
const { ApiError } = await import("../lib/api");

const p = { user: { id: "u1", full_name: "Rahim", email: "rahim@test.bd", phone: "+8801711000111", role: "member" }, username: null, birth_date: null, gender: "", bio: "", has_photo: true, photo_version: 7,
  location: {}, places: {}, postcode: "", custom: null, show_photo: true, show_district: false, show_bio: false, completion: { percent: 40, missing: [] }, account: { is_active: true, is_demo: false, created_at: "2026-11-01T00:00:00Z" },
  donor: { blood_group: "A+", last_donation: null, status: "available", eligible: true, next_eligible_date: null, paused_until: null, loc_from_area: true, public_id: "x" } };
const show = (at = "/admin/users/u1") => render(<MemoryRouter initialEntries={[at]}><Routes><Route path="/admin/users" element={<AdminUsers />} /><Route path="/admin/users/:id" element={<AdminProfile />} /></Routes></MemoryRouter>);
let current: object = p;
beforeEach(async () => {
  Object.values(api).forEach((f) => f.mockReset()); window.scrollTo = vi.fn() as never; current = p;
  api.get.mockImplementation(async (u: string) => u.startsWith("/api/admin/users?") ? [{ ...p.user, hospital_id: null, is_active: true, is_demo: false, is_donor: true }]
    : u === "/api/admin/users/u1/profile" ? current : { items: [], has_more: false, child_levels: {} });
  await act(async () => { await i18n.changeLanguage("en"); });
});

describe("admin: user profile", () => {
  it("opens from the user list and shows the private details, with the audit notice", async () => {
    show("/admin/users");
    fireEvent.click(await screen.findByRole("link", { name: "Profile of Rahim" }));
    expect(await screen.findByText("rahim@test.bd")).toBeInTheDocument();
    expect(screen.getByText(/Every view and change is recorded/)).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "Profile photo of Rahim" })).toHaveAttribute("src", "/api/admin/users/u1/photo?v=7");
    expect(screen.queryByText(/Only you/)).toBeNull(); expect(screen.getByText("Active")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Edit profile" })).toHaveAttribute("href", "/admin/users/u1#edit");
  });
  it("saves to that user, never to the admin's own profile", async () => {
    api.put.mockResolvedValue({ ...p, user: { ...p.user, full_name: "Rahim Uddin" } });
    show("/admin/users/u1#edit");
    fireEvent.change(await screen.findByLabelText(/^Full name/), { target: { value: "Rahim Uddin" } });
    expect(screen.getByLabelText("Email")).toBeDisabled();
    expect(screen.queryByText("What others can see")).toBeNull(); expect(screen.queryByRole("switch")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledTimes(1));
    expect(api.put.mock.calls[0][0]).toBe("/api/admin/users/u1/profile");
    expect(api.put.mock.calls[0][1]).toMatchObject({ full_name: "Rahim Uddin", base_version: 7 });
    expect(await screen.findByText("The profile is saved.")).toBeInTheDocument();
  });
  it("says so when the owner changed the profile meanwhile, and keeps the typed values", async () => {
    api.put.mockRejectedValue(new ApiError(409, "PROFILE_CHANGED", {}));
    show("/admin/users/u1#edit");
    fireEvent.change(await screen.findByLabelText(/^Full name/), { target: { value: "Typed" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText(/was changed in the meantime/)).toBeInTheDocument(); expect(screen.getByLabelText(/^Full name/)).toHaveValue("Typed");
  });
  it("offers no blood group for someone who isn't a donor", async () => {
    current = { ...p, donor: null }; show("/admin/users/u1#edit");
    expect(await screen.findByText(/Only they can become one/)).toBeInTheDocument(); expect(screen.queryByRole("radio")).toBeNull();
  });
  it("works in Bangla", async () => {
    await act(async () => { await i18n.changeLanguage("bn"); }); show();
    expect(await screen.findByText("ব্যবহারকারীর প্রোফাইল")).toBeInTheDocument(); expect(screen.getByText("সদস্য")).toBeInTheDocument();
  });
});
