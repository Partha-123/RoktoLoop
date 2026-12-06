import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import i18n from "../i18n";

const api = { get: vi.fn(), post: vi.fn(), put: vi.fn(), patch: vi.fn(), del: vi.fn() };
vi.mock("../lib/api", async (orig) => ({ ...(await orig<typeof import("../lib/api")>()), api }));
vi.mock("../lib/auth", () => ({ useAuth: () => ({ me: null, refresh: vi.fn() }) }));
vi.mock("../lib/photo", () => ({ fitJpeg: vi.fn(async () => "AAAA"), squareJpeg: vi.fn() }));
const { Register } = await import("../pages/Account");

beforeEach(async () => {
  Object.values(api).forEach((f) => f.mockReset());
  api.get.mockImplementation(async (u: string) => (u === "/api/hospitals/areas" ? [{ division: "Dhaka", count: 1, districts: [{ district: "Dhaka", count: 1, upazilas: [] }] }] : { items: [], has_more: false }));
  await act(async () => { await i18n.changeLanguage("en"); });
});

describe("sign up as hospital staff or doctor", () => {
  it("can't sign up as staff without an ID card, and sends a typed-in hospital", async () => {
    api.post.mockResolvedValue({});
    render(<MemoryRouter><Register /></MemoryRouter>);
    fireEvent.change(screen.getByLabelText(/^Full name/), { target: { value: "Dr Mita" } });
    fireEvent.change(screen.getByLabelText(/^Email/), { target: { value: "mita@test.bd" } });
    fireEvent.change(screen.getByLabelText(/^Mobile number/), { target: { value: "01712000077" } });
    fireEvent.change(screen.getByLabelText(/^Password/), { target: { value: "s3cure-pass-xyz" } });
    fireEvent.click(screen.getByRole("switch", { name: "I am hospital staff or a doctor" }));
    const create = screen.getByRole("button", { name: "Create account" });
    expect(create).toBeDisabled();
    // Hospital not in the list: typed in, before signing in.
    fireEvent.click(await screen.findByRole("button", { name: "My hospital is not listed" }));
    fireEvent.change(screen.getByLabelText(/^Hospital name/), { target: { value: "Mita Community Clinic" } });
    fireEvent.change(document.querySelector("dialog select")!, { target: { value: "Dhaka" } });
    fireEvent.click(screen.getByRole("button", { name: "Add hospital" }));
    expect(await screen.findByText("Mita Community Clinic")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(/^Your job or role/), { target: { value: "Doctor" } });
    expect(create).toBeDisabled();                     // still no ID card
    fireEvent.change(screen.getByLabelText(/^Photo of your staff ID card/), { target: { files: [new File(["x"], "c.jpg", { type: "image/jpeg" })] } });
    await screen.findByRole("img", { name: "Your staff ID card" });
    expect(create).toBeEnabled();
    fireEvent.click(create);
    await waitFor(() => expect(api.post).toHaveBeenCalledTimes(1));
    expect(api.post.mock.calls[0][0]).toBe("/api/auth/register");
    expect(api.post.mock.calls[0][1].staff).toEqual({ job_title: "Doctor", id_card: "AAAA", new_hospital: { name: "Mita Community Clinic", name_bn: "", district: "Dhaka" } });
  });
  it("a normal sign-up sends no staff details", async () => {
    api.post.mockResolvedValue({});
    render(<MemoryRouter><Register /></MemoryRouter>);
    fireEvent.change(screen.getByLabelText(/^Full name/), { target: { value: "Rahim" } });
    fireEvent.change(screen.getByLabelText(/^Email/), { target: { value: "r@test.bd" } });
    fireEvent.change(screen.getByLabelText(/^Mobile number/), { target: { value: "01712000078" } });
    fireEvent.change(screen.getByLabelText(/^Password/), { target: { value: "s3cure-pass-xyz" } });
    fireEvent.click(screen.getByRole("button", { name: "Create account" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledTimes(1));
    expect(api.post.mock.calls[0][1].staff).toBeUndefined();
  });
});
