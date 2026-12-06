import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import i18n from "../i18n";

const api = { get: vi.fn(), post: vi.fn(), put: vi.fn(), patch: vi.fn(), del: vi.fn() };
vi.mock("../lib/api", async (orig) => ({ ...(await orig<typeof import("../lib/api")>()), api }));
vi.mock("../lib/auth", () => ({ useAuth: () => ({ me: { id: "u1", role: "admin" }, refresh: vi.fn() }) }));
vi.mock("../lib/photo", () => ({ fitJpeg: vi.fn(async () => "AAAA"), squareJpeg: vi.fn() }));
const { default: StaffPage, AdminStaffRequests, ProfessionAsk } = await import("../pages/Staff");

const enam = { id: "enam", name_en: "Enam Medical College Hospital", name_bn: "এনাম মেডিকেল", area: "Savar", district: "Dhaka", lat: 23.8, lon: 90.2, verified: true, verification: "verified", is_active: true };
const req = { id: "r1", blood_group: "O-", required_units: 2, urgency: "critical", deadline: "2030-01-01T10:00:00Z", status: "open", fulfillment_status: "looking_for_donors",
  confirmed_units: 0, pending_units: 1, remaining_units: 2, open_units: 1, verified: false, note: "", created_at: "2029-12-31T10:00:00Z", hospital: enam, pledges_to_confirm: 1 };
let me: object;
const page = () => render(<MemoryRouter><StaffPage /></MemoryRouter>);

beforeEach(async () => {
  Object.values(api).forEach((f) => f.mockReset()); window.scrollTo = vi.fn() as never;
  api.get.mockImplementation(async (u: string) => (u === "/api/staff/me" ? me
    : u.startsWith("/api/staff/requests") ? { hospital: enam, items: [req] }
      : u.startsWith("/api/hospitals?paged") ? { items: [enam], has_more: false } : u === "/api/hospitals/areas" ? [] : []));
  await act(async () => { await i18n.changeLanguage("en"); });
});

describe("hospital staff", () => {
  it("a member picks a hospital, writes a role and sends the request", async () => {
    me = { role: "member", hospital: null, request: null, can_apply: true };
    api.post.mockResolvedValue({});
    page();
    fireEvent.change(await screen.findByLabelText(/^Your hospital/), { target: { value: "enam" } });
    fireEvent.click(await screen.findByRole("button", { name: /Enam Medical College Hospital/ }, { timeout: 2000 }));
    const send = screen.getByRole("button", { name: "Send request" });
    expect(send).toBeDisabled();
    fireEvent.change(screen.getByLabelText(/^Your job or role/), { target: { value: "Blood bank officer" } });
    expect(send).toBeDisabled();                       // the ID card photo is required
    expect(screen.getByText(/Only you and RoktoLoop admins can see this picture\. Once added, you can't remove it yourself/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(/^Photo of your staff ID card/), { target: { files: [new File(["x"], "card.jpg", { type: "image/jpeg" })] } });
    expect(await screen.findByRole("img", { name: "Your staff ID card" })).toHaveAttribute("src", "data:image/jpeg;base64,AAAA");
    fireEvent.click(send);
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/api/staff/request", { hospital_id: "enam", job_title: "Blood bank officer", note: "", id_card: "AAAA" }));
    expect(screen.getByText(/can't change hospital details/)).toBeInTheDocument();
  });
  it("shows a waiting request with a cancel button", async () => {
    me = { role: "member", hospital: null, can_apply: false, request: { id: "s1", kind: "join", status: "pending", job_title: "Nurse", note: "", review_note: "", created_at: "2026-12-05T08:00:00Z", reviewed_at: null, hospital: enam, has_id_card: true }, id_card_request_id: "s1", removal_request: null };
    page();
    expect(await screen.findByText("Waiting for an admin")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Cancel request" })).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "Your staff ID card" })).toHaveAttribute("src", "/api/staff/requests/s1/id-card");
  });
  it("approved staff see their hospital's requests and what to confirm", async () => {
    me = { role: "hospital_staff", profession: "Nurse", hospital: enam, request: null, can_apply: false };
    page();
    expect(await screen.findByText("You are hospital staff at Enam Medical College Hospital.")).toBeInTheDocument();
    expect(await screen.findByText("Pledges to confirm: 1")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open request" })).toHaveAttribute("href", "/requests/r1");
    expect(screen.queryByRole("button", { name: "Send request" })).toBeNull();
    expect(screen.getByText("Nurse")).toBeInTheDocument();
  });
  it("admins and volunteers are not offered the form", async () => {
    me = { role: "volunteer", hospital: null, request: null, can_apply: false };
    page();
    expect(await screen.findByText(/You are a Volunteer/)).toBeInTheDocument();
  });
  it("admins approve a waiting request", async () => {
    api.get.mockImplementation(async () => [{ id: "s1", kind: "join", status: "pending", job_title: "Nurse", note: "Ward 3", review_note: "", created_at: "2026-12-05T08:00:00Z", reviewed_at: null,
      hospital: { ...enam, verification: "suggested" }, has_id_card: true, user: { id: "u2", full_name: "Rina", email: "rina@test.bd", role: "member", profession: "" } },
      { id: "s2", kind: "profession", status: "pending", job_title: "Senior nurse", note: "", review_note: "", created_at: "2026-12-05T08:00:00Z", reviewed_at: null,
      hospital: null, has_id_card: false, user: { id: "u3", full_name: "Mita", email: "mita@test.bd", role: "hospital_staff", profession: "Nurse" } }]);
    api.post.mockResolvedValue({});
    const decided = vi.fn();
    render(<MemoryRouter><AdminStaffRequests onDecided={decided} /></MemoryRouter>);
    expect(await screen.findByText(/Check it in Admin → Hospitals/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /View ID card/ })).toHaveAttribute("href", "/api/staff/requests/s1/id-card");
    expect(screen.getByText("From “Nurse” to “Senior nurse”")).toBeInTheDocument();
    fireEvent.click(screen.getAllByRole("button", { name: "Approve" })[0]);
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/api/admin/staff-requests/s1/approve", { note: "" }));
    expect(decided).toHaveBeenCalled();
  });
  it("works in Bangla", async () => {
    await act(async () => { await i18n.changeLanguage("bn"); });
    me = { role: "member", hospital: null, request: null, can_apply: true };
    page();
    expect(await screen.findByText("হাসপাতাল কর্মী হিসেবে যোগ দিতে অনুরোধ করুন")).toBeInTheDocument();
  });
  it("the profession can't be edited by its owner, only asked for", async () => {
    api.post.mockResolvedValue({});
    render(<MemoryRouter><ProfessionAsk p={{ profession: "Nurse", profession_request: null }} /></MemoryRouter>);
    expect(screen.getByText(/Only an admin can change your profession/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Ask to change profession" }));
    fireEvent.change(screen.getByLabelText(/^New profession/), { target: { value: "Senior nurse" } });
    fireEvent.click(screen.getByRole("button", { name: "Send request" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/api/staff/profession", { profession: "Senior nurse", note: "" }));
    expect(await screen.findByText("Waiting for an admin: change to “Senior nurse”.")).toBeInTheDocument();
  });
  it("staff ask an admin to remove their ID card; there is no delete button", async () => {
    me = { role: "hospital_staff", profession: "Nurse", hospital: enam, request: null, can_apply: false, id_card_request_id: "s1", removal_request: null };
    api.post.mockResolvedValue({});
    page();
    expect(await screen.findByRole("img", { name: "Your staff ID card" })).toHaveAttribute("src", "/api/staff/requests/s1/id-card");
    expect(screen.queryByRole("button", { name: /^(Delete|Remove)/ })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Ask an admin to remove it" }));
    fireEvent.change(screen.getByLabelText(/^Why should it be removed/), { target: { value: "I left the hospital" } });
    fireEvent.click(screen.getByRole("button", { name: "Send request" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/api/staff/id-card/removal", { note: "I left the hospital" }));
  });
  it("staff without a card can add one", async () => {
    me = { role: "hospital_staff", profession: "", hospital: enam, request: null, can_apply: false, id_card_request_id: null, removal_request: null };
    api.post.mockResolvedValue({});
    page();
    const add = await screen.findByRole("button", { name: "Add ID card" });
    expect(add).toBeDisabled();
    fireEvent.change(screen.getByLabelText(/^Photo of your staff ID card/), { target: { files: [new File(["x"], "c.jpg", { type: "image/jpeg" })] } });
    await screen.findByRole("img", { name: "Your staff ID card" });
    fireEvent.click(add);
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/api/staff/id-card", { id_card: "AAAA" }));
  });
});
