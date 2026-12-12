import { Component, Suspense } from "react";
import type { ReactNode } from "react";
import { ErrorBanner, Loading } from "./ui";

// A full reload also clears rejected lazy imports and fetches the current asset URLs.
export default class PageBoundary extends Component<
  { children: ReactNode },
  { failed: boolean }
> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    if (this.state.failed) {
      return (
        <ErrorBanner
          message="頁面載入失敗，可能是網路中斷或應用程式已更新。請重新載入，或使用導覽列前往其他頁面。"
          onRetry={() => window.location.reload()}
        />
      );
    }

    return (
      <Suspense fallback={<Loading label="頁面載入中…" />}>
        {this.props.children}
      </Suspense>
    );
  }
}
