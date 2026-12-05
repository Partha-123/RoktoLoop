import { Route, Routes } from "react-router-dom";
import Layout from "./components/Layout";
import { RequireAuth } from "./components/Guards";
import { About, Contact, DonateInfo, Faq, Home, HowItWorks, Legal, NotFound } from "./pages/Public";
import { CreateRequest, RequestDetail, RequestsList } from "./pages/Requests";
import { FindDonors, HospitalDetail, Hospitals } from "./pages/Places";
import { Dashboard, DonorProfile, Forgot, Login, Notifications, Register, Reset, Settings } from "./pages/Account";
import { AdminAudit, AdminFulfilment, AdminLayout, AdminOverview, AdminPolicy, AdminRequests, AdminUsers } from "./pages/admin/Admin";
import { AdminDirectory, AdminDonations, AdminPlans, AdminRules } from "./pages/admin/AdminExtra";
import Profile, { AdminProfile } from "./pages/Profile";
import { AdminPlaces } from "./pages/admin/AdminPlaces";
import { JoinPool, MyDonations, PlanDetail, Plans, PublicProfile } from "./pages/Features";
import StaffPage from "./pages/Staff";

export default function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Home />} />
        <Route path="about" element={<About />} />
        <Route path="how-it-works" element={<HowItWorks />} />
        <Route path="donate-info" element={<DonateInfo />} />
        <Route path="faq" element={<Faq />} />
        <Route path="contact" element={<Contact />} />
        <Route path="privacy" element={<Legal kind="privacy" />} />
        <Route path="terms" element={<Legal kind="terms" />} />
        <Route path="find-donors" element={<FindDonors />} />
        <Route path="hospitals" element={<Hospitals />} />
        <Route path="hospitals/:id" element={<HospitalDetail />} />
        <Route path="requests" element={<RequestsList />} />
        <Route path="requests/new" element={<CreateRequest />} />
        <Route path="requests/:id" element={<RequestDetail />} />
        <Route path="login" element={<Login />} />
        <Route path="register" element={<Register />} />
        <Route path="forgot-password" element={<Forgot />} />
        <Route path="reset-password" element={<Reset />} />
        <Route path="dashboard" element={<RequireAuth><Dashboard /></RequireAuth>} />
        <Route path="donor/profile" element={<RequireAuth><DonorProfile /></RequireAuth>} />
        <Route path="notifications" element={<RequireAuth><Notifications /></RequireAuth>} />
        <Route path="settings" element={<RequireAuth><Settings /></RequireAuth>} />
        <Route path="profile" element={<RequireAuth><Profile /></RequireAuth>} />
        <Route path="donor/donations" element={<RequireAuth><MyDonations /></RequireAuth>} />
        <Route path="donors/:id" element={<PublicProfile />} />
        <Route path="plans" element={<RequireAuth><Plans /></RequireAuth>} />
        <Route path="plans/:id" element={<RequireAuth><PlanDetail /></RequireAuth>} />
        <Route path="join/:code" element={<JoinPool />} />
        <Route path="staff" element={<RequireAuth><StaffPage /></RequireAuth>} />
        <Route path="admin" element={<RequireAuth roles={["admin", "volunteer"]}><AdminLayout /></RequireAuth>}>
          <Route index element={<AdminOverview />} />
          <Route path="requests" element={<AdminRequests />} />
          <Route path="requests/:id" element={<AdminFulfilment />} />
          <Route path="policy" element={<AdminPolicy />} />
          <Route path="users" element={<RequireAuth roles={["admin"]}><AdminUsers /></RequireAuth>} />
          <Route path="users/:id" element={<RequireAuth roles={["admin"]}><AdminProfile /></RequireAuth>} />
          <Route path="hospitals" element={<RequireAuth roles={["admin"]}><AdminDirectory /></RequireAuth>} />
          <Route path="places" element={<RequireAuth roles={["admin"]}><AdminPlaces /></RequireAuth>} />
          <Route path="donations" element={<RequireAuth roles={["admin"]}><AdminDonations /></RequireAuth>} />
          <Route path="rules" element={<AdminRules />} />
          <Route path="plans" element={<AdminPlans />} />
          <Route path="audit" element={<RequireAuth roles={["admin"]}><AdminAudit /></RequireAuth>} />
        </Route>
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  );
}
