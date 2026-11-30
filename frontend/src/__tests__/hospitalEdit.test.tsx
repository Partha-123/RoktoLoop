import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import i18n from "../i18n";

const api = { get: vi.fn(), post: vi.fn(), put: vi.fn(), patch: vi.fn(), del: vi.fn() };
vi.mock("../lib/api", async (orig) => ({ ...(await orig<typeof import("../lib/api")>()), api }));
vi.mock("../lib/auth", () => ({ useAuth: () => ({ me: { id: "u", role: "admin" } }) }));
const { AdminDirectory } = await import("../pages/admin/AdminExtra");
const { ApiError } = await import("../lib/api");

const h = { id: "h1", name_en: "Old Hospital", name_bn: "", area: "", district: "Tangail", upazila: "Sadar", division: "Dhaka", type: "hospital", lat: 24.25, lon: 89.92,
  verified: false, verification: "imported", is_active: true, source: "osm", ownership: "", has_emergency: null, has_blood_bank: false, aliases: [], phone: "0123",
  division_id: "D", district_id: "T", upazila_id: "S", city_corporation_id: null, thana_id: null };
const place: Record<string, object> = { D: { id: "D", level: "division", name_en: "Dhaka", name_bn: "" }, T: { id: "T", level: "district", name_en: "Tangail", name_bn: "" }, S: { id: "S", level: "upazila", name_en: "Sadar", name_bn: "" } };

beforeEach(async () => {
  Object.values(api).forEach((f) => f.mockReset());
  HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  HTMLDialogElement.prototype.close = function () { this.open = false; };
  api.get.mockImplementation(async (u: string) => u.includes("coverage") ? { total: 1, districts_with_data: 1, missing_bangla_name: 0, approximate_location: 0, pending_suggestions: 0, by_type: {}, by_division: {} }
    : u.startsWith("/api/admin/hospitals?") ? { total: 1, items: [h] } : { ...place[u.split("/").pop()!], child_levels: { upazila: 1 } });
  await act(async () => { await i18n.changeLanguage("en"); });
});
async function open() {
  render(<MemoryRouter><AdminDirectory /></MemoryRouter>);
  fireEvent.click(await screen.findByRole("button", { name: "Edit" }));
  const form = screen.getByRole("form", { name: "Edit Old Hospital" });
  await within(form).findByText(/Sadar, Tangail, Dhaka/);
  return within(form);
}
const type = (f: ReturnType<typeof within>, l: string | RegExp, v: string) => fireEvent.change(f.getByLabelText(l), { target: { value: v } });
const save = (f: ReturnType<typeof within>) => fireEvent.click(f.getByRole("button", { name: "Save" }));

describe("admin hospital edit", () => {
  it("opens filled in and sends only what changed", async () => {
    api.patch.mockResolvedValue({ ...h, name_en: "New Hospital" });
    const f = await open();
    expect(f.getByLabelText("Phone")).toHaveValue("0123");
    type(f, /^Name \(English\)/, " New Hospital "); type(f, "Phone", ""); type(f, "Emergency service", "yes"); type(f, "Ownership", "government");
    save(f);
    await waitFor(() => expect(api.patch).toHaveBeenCalledWith("/api/admin/hospitals/h1/details", { name_en: "New Hospital", phone: "", ownership: "government", has_emergency: true }));
    expect(await screen.findByText("New Hospital was updated.")).toBeInTheDocument();
    expect(screen.queryByRole("form")).toBeNull();
  });
  it("marks wrong values and sends nothing", async () => {
    const f = await open();
    type(f, /^Name \(English\)/, "ab"); type(f, "Postcode", "12"); type(f, "Website", "javascript:alert(1)"); type(f, /^Latitude/, "10");
    save(f);
    for (const m of ["Enter at least 3 letters.", "A postcode has 4 digits.", "The website must start with http:// or https://", "Enter a latitude from 20.5 to 26.7."]) expect(f.getByText(m)).toBeInTheDocument();
    expect(api.patch).not.toHaveBeenCalled();
  });
  it("says so when nothing changed, and cancel discards", async () => {
    const f = await open();
    save(f); expect(f.getByText("Nothing was changed.")).toBeInTheDocument(); expect(api.patch).not.toHaveBeenCalled();
    type(f, "Phone", "9"); fireEvent.click(f.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("form")).toBeNull(); expect(api.patch).not.toHaveBeenCalled();
  });
  it("keeps the form and the typed values when the server refuses", async () => {
    api.patch.mockRejectedValue(new ApiError(422, "INVALID_FACILITY_TYPE", {}));
    const f = await open(); type(f, "Phone", "999"); save(f);
    expect(await f.findByText("Choose a facility type.")).toBeInTheDocument();
    expect(f.getByLabelText("Phone")).toHaveValue("999"); expect(f.getByRole("button", { name: "Save" })).toBeEnabled();
  });
  it("asks before deactivating", async () => {
    api.post.mockResolvedValue({});
    render(<MemoryRouter><AdminDirectory /></MemoryRouter>);
    const b = () => screen.getByRole("button", { name: "Deactivate" });
    fireEvent.click(await screen.findByRole("button", { name: "Deactivate" }));
    expect(api.post).not.toHaveBeenCalled();
    const d = within(screen.getByRole("dialog", { name: "Deactivate Old Hospital?" }));
    fireEvent.click(d.getByRole("button", { name: "Cancel" })); expect(api.post).not.toHaveBeenCalled();
    fireEvent.click(b()); fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Deactivate" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/api/admin/hospitals/h1/review", { action: "deactivate" }));
  });
  it("is labelled in Bangla", async () => {
    await act(async () => { await i18n.changeLanguage("bn"); });
    render(<MemoryRouter><AdminDirectory /></MemoryRouter>);
    fireEvent.click(await screen.findByRole("button", { name: "সম্পাদনা" }));
    expect(screen.getByLabelText("পোস্টকোড")).toBeInTheDocument(); expect(screen.getByText("আমদানি করা", { selector: "span" })).toBeInTheDocument();
    await screen.findByText(/Tangail/, { selector: "p" });
  });
  it("never lets a slower, older search answer replace the newer one", async () => {
    const base = api.get.getMockImplementation()!;
    let slow: (v: unknown) => void = () => {};
    api.get.mockImplementation((u: string) => u.startsWith("/api/admin/hospitals?")
      ? u.includes("q=Enam") ? Promise.resolve({ total: 1, items: [{ ...h, id: "h2", name_en: "Enam Hospital" }] }) : new Promise((ok) => { slow = ok; }) : base(u));
    render(<MemoryRouter><AdminDirectory /></MemoryRouter>);
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "Enam" } });
    expect(await screen.findByText("Enam Hospital")).toBeInTheDocument();
    await act(async () => { slow({ total: 1, items: [h] }); });
    expect(screen.getByText("Enam Hospital")).toBeInTheDocument(); expect(screen.queryByText("Old Hospital")).toBeNull();
  });
});
