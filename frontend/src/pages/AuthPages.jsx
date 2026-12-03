import { SignIn, SignUp } from "@clerk/react";

function AuthLayout({ children, testId }) {
  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-zinc-50 px-4 py-12" data-testid={testId}>
      <div className="mb-8 text-center">
        <div className="font-cal text-3xl tracking-tight text-zinc-900">Cal.diy</div>
        <p className="mt-2 text-sm text-zinc-500">Scheduling infrastructure for everyone.</p>
      </div>
      {children}
    </div>
  );
}

export function SignInPage() {
  return (
    <AuthLayout testId="sign-in-page">
      <SignIn routing="path" path="/sign-in" signUpUrl="/sign-up" withSignUp />
    </AuthLayout>
  );
}

export function SignUpPage() {
  return (
    <AuthLayout testId="sign-up-page">
      <SignUp routing="path" path="/sign-up" signInUrl="/sign-in" />
    </AuthLayout>
  );
}
