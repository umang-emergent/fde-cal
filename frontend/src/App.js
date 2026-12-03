import "@/App.css";
import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Toaster } from "sonner";
import ClerkAuthProvider from "@/components/auth/ClerkAuthProvider";
import Protected, { RootRedirect } from "@/components/Protected";
import { SignInPage, SignUpPage } from "@/pages/AuthPages";
import Onboarding from "@/pages/Onboarding";
import EventTypes from "@/pages/EventTypes";
import EventTypeDetail from "@/pages/EventTypeDetail";
import Bookings from "@/pages/Bookings";
import Availability from "@/pages/Availability";
import AvailabilityDetail from "@/pages/AvailabilityDetail";
import Apps from "@/pages/Apps";
import Settings from "@/pages/Settings";
import Teams, { TeamDetail } from "@/pages/Teams";
import PublicProfile from "@/pages/PublicProfile";
import BookingPage from "@/pages/BookingPage";
import BookingSuccess, { Reschedule } from "@/pages/BookingSuccess";

const queryClient = new QueryClient({ defaultOptions: { queries: { refetchOnWindowFocus: false, staleTime: 15000 } } });

const P = (el, onboarding = false) => <Protected onboarding={onboarding}>{el}</Protected>;

function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <ClerkAuthProvider>
          <Toaster position="bottom-center" toastOptions={{ className: "font-sans" }} />
          <Routes>
            <Route path="/" element={<RootRedirect />} />
            <Route path="/sign-in/*" element={<SignInPage />} />
            <Route path="/sign-up/*" element={<SignUpPage />} />
            <Route path="/onboarding" element={P(<Onboarding />, true)} />
            <Route path="/event-types" element={P(<EventTypes />)} />
            <Route path="/event-types/:id" element={P(<EventTypeDetail />)} />
            <Route path="/bookings" element={<Navigate to="/bookings/upcoming" replace />} />
            <Route path="/bookings/:status" element={P(<Bookings />)} />
            <Route path="/availability" element={P(<Availability />)} />
            <Route path="/availability/:id" element={P(<AvailabilityDetail />)} />
            <Route path="/apps" element={P(<Apps />)} />
            <Route path="/settings" element={<Navigate to="/settings/my-account/profile" replace />} />
            <Route path="/settings/my-account/:section" element={P(<Settings />)} />
            <Route path="/settings/developer/:section" element={P(<Settings />)} />
            <Route path="/teams" element={P(<Teams />)} />
            <Route path="/teams/:id" element={P(<TeamDetail />)} />
            <Route path="/team/:teamSlug" element={<PublicProfile />} />
            <Route path="/team/:teamSlug/:slug" element={<BookingPage />} />
            <Route path="/booking/:uid" element={<BookingSuccess />} />
            <Route path="/reschedule/:uid" element={<Reschedule />} />
            <Route path="/:username" element={<PublicProfile />} />
            <Route path="/:username/:slug" element={<BookingPage />} />
          </Routes>
        </ClerkAuthProvider>
      </BrowserRouter>
    </QueryClientProvider>
  );
}

export default App;
