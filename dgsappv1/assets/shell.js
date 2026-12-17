(function () {
  "use strict";

  const params = new URLSearchParams(window.location.search);
  const RAIL_KEY = "dgs-rail-collapsed";
  const GROUPS_KEY = "dgs-nav-groups";

  const DASHBOARD_GROUPS = [
    {
      id: "executive",
      label: "Executive",
      items: [
        { id: "dash-executive", route: "/executive", label: "Executive", requireArea: "dgs_performance" },
        { id: "dash-market", route: "/market", label: "Market", requireArea: "dgs_performance" },
      ],
    },
    {
      id: "operations",
      label: "Operations",
      items: [
        { id: "dash-field", route: "/field", label: "Field", requireArea: "dgs_tech_dashboard" },
        {
          id: "dash-capacity",
          route: "/capacity",
          label: "Capacity",
          requireArea: "dgs_capacity_dashboard",
        },
      ],
    },
    {
      id: "performance",
      label: "Performance",
      items: [
        { id: "dash-performance", route: "/performance", label: "Performance", requireArea: "dgs_performance" },
        { id: "dash-commission", route: "/finance", label: "Commission", requireArea: "dgs_finance_dashboard" },
      ],
    },
    {
      id: "validation",
      label: "Validation",
      items: [
        { id: "dash-analyst", route: "/analyst", label: "Analyst", requireArea: "dgs_analyst" },
        { id: "dash-identification", route: "/commission", label: "Identification", requireArea: "dgs_commission" },
        {
          id: "dash-theme-software",
          route: "/theme-software",
          label: "Theme / Software",
          requireArea: "dgs_theme_software_queue",
        },
      ],
    },
  ];

  function dashboardMenuItems() {
    return DASHBOARD_GROUPS.map((group) => ({
      id: `dash-sub-${group.id}`,
      label: group.label,
      href: `dashboard.html?view=${group.items[0].route.slice(1)}`,
      requireAnyOf: group.items.map((item) => item.requireArea).filter(Boolean),
    }));
  }

  /**
   * Tech pilot nav lock (2026-10-29). Users with Field dashboard and without
   * org executive browse (dgs_performance) only see this allowlist — even when
   * a page is otherwise open to any signed-in employee.
   *
   * Dashboard → Operations → Field
   * Inventory → Truck, Slot Master
   * Commerce → Vendors, Casinos
   * Operations → Projects, Work Orders
   * Reference → Documents
   */
  const TECH_PILOT_NAV_IDS = new Set([
    "dash-sub-operations",
    "truck_inventory",
    "slot_master",
    "vendors",
    "casinos",
    "projects",
    "work_orders",
    "documents",
  ]);

  const NAV_GROUPS = [
    {
      id: "revenue",
      label: "Dashboard",
      items: dashboardMenuItems(),
    },
    {
      id: "inventory",
      label: "Inventory",
      defaultOpen: true,
      items: [
        {
          id: "warehouse",
          label: "Warehouse",
          href: "warehouse.html",
          requireAnyOf: ["dgs_warehouse"],
        },
        {
          id: "truck_inventory",
          label: "Truck",
          href: "truck-inventory.html",
          requireAnyOf: ["dgs_truck_inventory"],
        },
        {
          id: "parts_inventory",
          label: "Parts",
          href: "parts-inventory.html",
          requireAnyOf: ["dgs_parts_inventory"],
        },
        { id: "slot_master", label: "Slot Master", href: "slot_master.html" },
        { id: "contracts", label: "Contracts", href: "contracts-v2.html", requireAnyOf: ["dgs_contracts"] },
        {
          id: "assets",
          label: "Assets",
          href: "assets-v2.html",
          requireAnyOf: ["dgs_assets"],
        },
      ],
    },
    {
      id: "commerce",
      label: "Commerce",
      items: [
        { id: "vendors", label: "Vendors", href: "vendors-v2.html" },
        { id: "casinos", label: "Casinos", href: "casinos-v2.html" },
      ],
    },
    {
      // Sales pipeline home (2026-12-17). Goals + Deal Calculator + Deals + Workbench.
      id: "sales",
      label: "Sales",
      items: [
        {
          id: "sales_goals",
          label: "Goals",
          href: "sales-goals.html",
          requireAnyOf: ["dgs_deals"],
        },
        {
          id: "deal_calc",
          label: "Deal Calculator",
          href: "deal-calc.html",
          requireAnyOf: ["dgs_deals"],
        },
        { id: "deals", label: "Deals", href: "deals-v2.html", requireAnyOf: ["dgs_deals"] },
        {
          id: "project_workbench",
          label: "Project Workbench",
          href: "project-workbench.html",
          requireAnyOf: ["dgs_projects_workbench"],
        },
      ],
    },
    {
      id: "operations",
      label: "Operations",
      items: [
        { id: "projects", label: "Projects", href: "projects.html" },
        {
          id: "work_orders",
          label: "Work Orders",
          href: "work-orders.html",
          requireAnyOf: ["dgs_work_orders"],
        },
        {
          id: "software_vault",
          label: "Software Vault",
          href: "software-vault.html",
          requireAnyOf: ["dgs_software_vault"],
        },
      ],
    },
    {
      id: "finance",
      label: "Finance",
      items: [
        {
          id: "expenses",
          label: "Expenses",
          href: "expenses.html",
          requireAnyOf: ["expenses"],
        },
        {
          id: "expenses_mass",
          label: "Mass Edit",
          href: "expenses-mass-edit.html",
          requireAnyOf: ["dgs_expenses_mass_edit"],
        },
      ],
    },
    {
      id: "admin",
      label: "Admin",
      items: [
        {
          id: "employees_admin",
          label: "Employees",
          href: "employees-admin.html",
          requireAnyOf: ["employees", "roles"],
        },
      ],
    },
    {
      id: "reference",
      label: "Reference",
      items: [{ id: "documents", label: "Documents", href: "documents.html" }],
    },
    {
      id: "workspace",
      label: "Workspace",
      items: [
        {
          id: "assistant",
          label: "Assistant",
          href: "assistant.html",
          requireAnyOf: ["dgs_assistant"],
        },
        {
          id: "mail_intake",
          label: "Mail Intake",
          href: "mail-intake.html",
          requireAnyOf: ["dgs_mail_intake"],
        },
        {
          id: "container_logs",
          label: "Container Logs",
          href: "container-logs.html",
          requireAnyOf: ["dgs_container_logs"],
          newWindow: true,
        },
      ],
    },
  ];

  const READ_LEVELS = {
    READ_ONLY: 1,
    UPDATES_ONLY: 1,
    ADDS_ONLY: 1,
    ADDS_AND_UPDATES: 1,
    ALL_CHANGES: 1,
  };

  let analystOpenMonths = 0;
  let commissionOpenMonths = 0;
  let themeSoftwareOpen = 0;

  let dashboardBundlePromise = null;
  const MOBILE_TOP_NAV_MQ = window.matchMedia("(max-width: 900px)");

  function permissionMap() {
    const user = window.DGSAuth && DGSAuth.getUser && DGSAuth.getUser();
    return (user && user.permissions) || {};
  }

  function gatesActive() {
    return Boolean(window.DGSAuth && DGSAuth.isAuthRequired && DGSAuth.isAuthRequired());
  }

  function hasAreaRead(area) {
    if (!area) return true;
    if (!gatesActive()) return true;
    const level = permissionMap()[area];
    return Boolean(level && READ_LEVELS[level]);
  }

  function hasAnyAreaRead(areas) {
    if (!areas || !areas.length) return true;
    if (!gatesActive()) return true;
    return areas.some((a) => hasAreaRead(a));
  }

  function usesTechPilotNav() {
    // Field tech shape: has Field dashboard, no org Executive/Market browse.
    // Uses permissions (not role name) so Dev View-As still previews correctly.
    return hasAreaRead("dgs_tech_dashboard") && !hasAreaRead("dgs_performance");
  }

  function navItemAllowedForUser(item) {
    if (!item) return true;
    if (!hasAnyAreaRead(item.requireAnyOf)) return false;
    if (usesTechPilotNav() && !TECH_PILOT_NAV_IDS.has(item.id)) return false;
    return true;
  }

  function visibleNavGroups() {
    return NAV_GROUPS.map((group) => {
      if (group.subgroups) {
        const subgroups = group.subgroups
          .map((sub) => ({
            ...sub,
            items: sub.items.filter((item) => navItemAllowedForUser(item)),
          }))
          .filter((sub) => sub.items.length > 0);
        return { ...group, subgroups };
      }
      return {
        ...group,
        items: (group.items || []).filter((item) => navItemAllowedForUser(item)),
      };
    }).filter((group) => (group.subgroups ? group.subgroups.length > 0 : group.items.length > 0));
  }

  function visibleDashboardGroups() {
    return DASHBOARD_GROUPS.map((group) => ({
      ...group,
      items: group.items.filter((item) => !item.requireArea || hasAreaRead(item.requireArea)),
    })).filter((group) => group.items.length > 0);
  }

  function visibleDashboardNav() {
    return visibleDashboardGroups().flatMap((group) => group.items);
  }

  function navItemLabel(item) {
    if (item.id === "dash-analyst" && analystOpenMonths > 0) {
      return `${item.label} (${analystOpenMonths})`;
    }
    if (item.id === "dash-identification" && commissionOpenMonths > 0) {
      return `${item.label} (${commissionOpenMonths})`;
    }
    if (item.id === "dash-theme-software" && themeSoftwareOpen > 0) {
      return `${item.label} (${themeSoftwareOpen})`;
    }
    return item.label;
  }

  function dashboardGroupForRoute(route) {
    const path = route && route.startsWith("/") ? route : `/${route || "executive"}`;
    return DASHBOARD_GROUPS.find((group) => group.items.some((item) => item.route === path)) || null;
  }

  function visibleItemsInGroup(group) {
    if (!group) return [];
    return group.items.filter((item) => !item.requireArea || hasAreaRead(item.requireArea));
  }

  function resolveNavActiveId(activeId) {
    if (activeId !== "dashboard") return activeId;
    const view = (new URLSearchParams(window.location.search).get("view") || "executive").replace(/^\//, "");
    const group = dashboardGroupForRoute(`/${view}`);
    return group ? `dash-sub-${group.id}` : activeId;
  }

  function revealActiveNavGroup(activeId) {
    const resolved = resolveNavActiveId(activeId);
    const state = loadGroupState();
    let changed = false;
    function mark(id) {
      if (state[id] === true) return;
      state[id] = true;
      changed = true;
    }
    for (const group of NAV_GROUPS) {
      if (group.subgroups) {
        for (const sub of group.subgroups) {
          if (!sub.items.some((item) => item.id === resolved)) continue;
          mark(group.id);
        }
        continue;
      }
      if ((group.items || []).some((item) => item.id === resolved)) mark(group.id);
    }
    if (changed) saveGroupState(state);
  }

  function refreshAppNav(activeId) {
    const id = activeId || "dashboard";
    revealActiveNavGroup(id);
    renderAppSidebar(id);
    if (usesMobileTopNav()) syncMobileTopNav(id);
  }

  function findNavItem(activeId) {
    for (const group of NAV_GROUPS) {
      const lists = group.subgroups
        ? group.subgroups.map((sub) => sub.items)
        : [group.items || []];
      for (const items of lists) {
        for (const item of items) {
          if (item.id === activeId) return item;
        }
      }
    }
    return null;
  }

  function showAccessDenied(message) {
    const main =
      document.querySelector(".dgs-main") ||
      document.querySelector("main") ||
      document.body;
    if (!main) return;
    const box = document.createElement("div");
    box.className = "error-box";
    box.style.margin = "1.5rem";
    box.setAttribute("role", "alert");
    box.textContent =
      message || "You do not have access to this area. Ask an admin if you need it.";
    main.prepend(box);
  }

  function pageAccessAllowed(activeId) {
    if (!activeId) {
      // Hubs that boot with null (e.g. asset-hub) stay out of the tech pilot set.
      return !usesTechPilotNav();
    }
    // Dashboard shell is allowed for pilot techs; initDashboardPage remaps to Field.
    if (activeId === "dashboard") {
      if (!usesTechPilotNav()) return true;
      return hasAreaRead("dgs_tech_dashboard");
    }
    const resolved = resolveNavActiveId(activeId);
    const item = findNavItem(resolved) || findNavItem(activeId);
    if (!item) {
      return !usesTechPilotNav();
    }
    return navItemAllowedForUser(item);
  }

  function usesMobileTopNav() {
    // Default on for all shell pages; opt out with body.dgs-no-mobile-top-nav.
    return !document.body.classList.contains("dgs-no-mobile-top-nav");
  }

  function closeMobileMenu() {
    const menu = document.getElementById("dgs-mobile-menu");
    const btn = document.getElementById("dgs-mobile-menu-btn");
    if (menu) menu.hidden = true;
    if (btn) btn.setAttribute("aria-expanded", "false");
    document.body.classList.remove("dgs-mobile-menu-open");
  }

  function toggleMobileMenu() {
    const menu = document.getElementById("dgs-mobile-menu");
    const btn = document.getElementById("dgs-mobile-menu-btn");
    if (!menu || !btn) return;
    const open = menu.hidden;
    menu.hidden = !open;
    btn.setAttribute("aria-expanded", open ? "true" : "false");
    document.body.classList.toggle("dgs-mobile-menu-open", open);
  }

  function ensureMobileTopNav() {
    if (document.getElementById("dgs-mobile-topbar")) return;
    const bar = document.createElement("header");
    bar.id = "dgs-mobile-topbar";
    bar.className = "dgs-mobile-topbar";
    bar.hidden = true;
    bar.innerHTML = `
      <div class="dgs-mobile-topbar-row">
        <button type="button" id="dgs-mobile-menu-btn" class="dgs-mobile-menu-btn" aria-expanded="false" aria-controls="dgs-mobile-menu">
          <span class="dgs-mobile-menu-icon" aria-hidden="true">☰</span>
          <span class="dgs-mobile-menu-label">Menu</span>
        </button>
        <div class="dgs-mobile-topbar-brand">
          <span class="dgs-mobile-topbar-eyebrow">DGS Application</span>
        </div>
      </div>
      <div id="dgs-mobile-menu" class="dgs-mobile-menu" hidden></div>`;
    const sidebar = document.getElementById("dgs-sidebar");
    if (sidebar?.parentNode) {
      sidebar.parentNode.insertBefore(bar, sidebar.nextSibling);
    } else {
      document.body.insertBefore(bar, document.body.firstChild);
    }
  }

  function navAnchor(item, className, resolvedId) {
    const active = item.id === resolvedId ? " active" : "";
    const blank = item.newWindow ? ' target="_blank" rel="noopener noreferrer"' : "";
    return `<a href="${withApi(item.href)}" class="${className}${active}"${blank}>${navItemLabel(item)}</a>`;
  }

  function renderMobileTopNav(activeId) {
    const menu = document.getElementById("dgs-mobile-menu");
    if (!menu) return;

    const resolvedId = resolveNavActiveId(activeId);
    function mobileLinks(items, nested) {
      return items
        .map(
          (item) =>
            navAnchor(item, `dgs-mobile-menu-link${nested ? " dgs-mobile-menu-sublink" : ""}`, resolvedId)
        )
        .join("");
    }
    menu.innerHTML = visibleNavGroups()
      .map((group) => {
        const body = group.subgroups
          ? group.subgroups
              .map(
                (sub) => `
            <div class="dgs-mobile-menu-subgroup">
              <div class="dgs-mobile-menu-subgroup-label">${sub.label}</div>
              <nav class="dgs-mobile-menu-links" aria-label="${sub.label}">
                ${mobileLinks(sub.items, true)}
              </nav>
            </div>`
              )
              .join("")
          : `<nav class="dgs-mobile-menu-links" aria-label="${group.label}">${mobileLinks(group.items, false)}</nav>`;
        return `
        <section class="dgs-mobile-menu-group">
          <div class="dgs-mobile-menu-group-label">${group.label}</div>
          ${body}
        </section>`;
      })
      .join("");

    const account = document.getElementById("sidebar-account");
    if (account && !account.hidden) {
      const canDev =
        window.DGSAuth && DGSAuth.getCanViewAs && DGSAuth.getCanViewAs();
      menu.insertAdjacentHTML(
        "beforeend",
        `<section class="dgs-mobile-menu-group dgs-mobile-menu-account">
          <div class="dgs-mobile-menu-group-label">Account</div>
          <div class="dgs-mobile-menu-account-row">
            <span class="dgs-mobile-menu-user" id="dgs-mobile-user-label"></span>
            <div class="dgs-mobile-menu-account-actions">
              <button type="button" id="dgs-mobile-sign-out" class="dgs-mobile-signout">Sign out</button>
              ${
                canDev
                  ? `<button type="button" id="dgs-mobile-dev-view" class="dgs-mobile-dev-view" aria-expanded="false">Dev</button>`
                  : ""
              }
            </div>
          </div>
        </section>`
      );
      const userLabel = document.getElementById("user-label");
      const mobileUser = document.getElementById("dgs-mobile-user-label");
      if (userLabel && mobileUser) mobileUser.textContent = userLabel.textContent;
      const mobileSignOut = document.getElementById("dgs-mobile-sign-out");
      const signOut = document.getElementById("btn-sign-out");
      if (mobileSignOut && signOut) {
        mobileSignOut.onclick = () => signOut.click();
      }
      const mobileDev = document.getElementById("dgs-mobile-dev-view");
      const desktopDev = document.getElementById("dgs-dev-view-toggle");
      if (mobileDev && desktopDev) {
        mobileDev.onclick = () => desktopDev.click();
        mobileDev.setAttribute(
          "aria-expanded",
          desktopDev.getAttribute("aria-expanded") || "false"
        );
        mobileDev.classList.toggle("is-active", desktopDev.classList.contains("is-active"));
      }
    }
  }

  function syncMobileTopNav(activeId) {
    if (!usesMobileTopNav()) return;
    ensureMobileTopNav();
    const bar = document.getElementById("dgs-mobile-topbar");
    if (!bar) return;
    if (!MOBILE_TOP_NAV_MQ.matches) {
      bar.hidden = true;
      document.body.classList.remove("dgs-mobile-top-nav-active", "dgs-mobile-menu-open");
      closeMobileMenu();
      return;
    }
    bar.hidden = false;
    document.body.classList.add("dgs-mobile-top-nav-active");
    renderMobileTopNav(activeId);
  }

  function wireMobileTopNav(activeId) {
    if (!usesMobileTopNav() || document.body.dataset.mobileTopNavWired) return;
    document.body.dataset.mobileTopNavWired = "1";

    document.addEventListener("click", (e) => {
      if (e.target.closest("#dgs-mobile-menu-btn")) {
        e.preventDefault();
        toggleMobileMenu();
        return;
      }
      const menu = document.getElementById("dgs-mobile-menu");
      if (!menu || menu.hidden) return;
      if (menu.contains(e.target)) {
        closeMobileMenu();
        return;
      }
      if (!e.target.closest(".dgs-mobile-topbar")) closeMobileMenu();
    });

    MOBILE_TOP_NAV_MQ.addEventListener("change", () => syncMobileTopNav(activeId));
  }

  function apiBase() {
    return window.DGSAuth ? DGSAuth.apiBase() : (params.get("api") || "https://api.collinsmediallc.com").replace(/\/$/, "");
  }

  function withApi(href) {
    const url = new URL(href, window.location.href);
    const api = params.get("api");
    if (!api) return url.pathname + url.search;
    if (!isLocalDev() && (api.includes("127.0.0.1") || api.includes("localhost"))) {
      return url.pathname + url.search;
    }
    url.searchParams.set("api", api);
    return url.pathname + url.search;
  }

  function isLocalDev() {
    const h = window.location.hostname;
    return h === "localhost" || h === "127.0.0.1";
  }

  function loadGroupState() {
    try {
      return JSON.parse(localStorage.getItem(GROUPS_KEY) || "{}");
    } catch (_e) {
      return {};
    }
  }

  function saveGroupState(state) {
    localStorage.setItem(GROUPS_KEY, JSON.stringify(state));
  }

  function isRailCollapsed() {
    return localStorage.getItem(RAIL_KEY) === "1";
  }

  function setRailCollapsed(collapsed) {
    localStorage.setItem(RAIL_KEY, collapsed ? "1" : "0");
    document.body.classList.toggle("dgs-rail-collapsed", collapsed);
    const btn = document.getElementById("dgs-rail-toggle");
    if (btn) btn.setAttribute("aria-expanded", collapsed ? "false" : "true");
    closeFlyout();
  }

  function closeFlyout() {
    const fly = document.getElementById("dgs-nav-flyout");
    if (fly) {
      fly.hidden = true;
      fly.innerHTML = "";
    }
  }

  function openFlyout(group, anchorEl, activeId) {
    const fly = document.getElementById("dgs-nav-flyout");
    if (!fly) return;
    fly.hidden = false;
    const resolvedId = resolveNavActiveId(activeId);
    function flyoutLinks(items) {
      return items
        .map(
          (item) =>
            navAnchor(item, "dgs-nav-flyout-link", resolvedId)
        )
        .join("");
    }
    const body = group.subgroups
      ? group.subgroups
          .map(
            (sub) =>
              `<div class="dgs-nav-flyout-sub">${sub.label}</div>${flyoutLinks(sub.items)}`
          )
          .join("")
      : flyoutLinks(group.items);
    fly.innerHTML = `
      <div class="dgs-nav-flyout-title">${group.label}</div>
      <nav class="dgs-nav-flyout-nav">${body}</nav>`;
    const sidebar = document.getElementById("dgs-sidebar");
    if (sidebar && anchorEl) {
      const sRect = sidebar.getBoundingClientRect();
      const aRect = anchorEl.getBoundingClientRect();
      fly.style.top = `${aRect.top}px`;
      fly.style.left = `${sRect.right + 8}px`;
    }
  }

  function renderAppSidebar(activeId) {
    const nav = document.getElementById("dgs-app-nav");
    if (!nav) return;
    const groupState = loadGroupState();
    nav.innerHTML = "";

    const resolvedId = resolveNavActiveId(activeId);
    for (const group of visibleNavGroups()) {
      const open = groupState[group.id] ?? group.defaultOpen ?? false;
      const section = document.createElement("div");
      section.className = "dgs-nav-group";

      const head = document.createElement("button");
      head.type = "button";
      head.className = "dgs-nav-group-head";
      const short = group.label.slice(0, 1);
      head.innerHTML = `<span class="dgs-nav-group-label">${group.label}</span><span class="dgs-nav-group-short" aria-hidden="true">${short}</span><span class="dgs-nav-chevron">${open ? "▾" : "▸"}</span>`;
      head.addEventListener("click", () => {
        if (document.body.classList.contains("dgs-rail-collapsed")) {
          openFlyout(group, head, activeId);
          return;
        }
        groupState[group.id] = !open;
        saveGroupState(groupState);
        renderAppSidebar(activeId);
      });
      section.appendChild(head);

      if (open && !document.body.classList.contains("dgs-rail-collapsed")) {
        const items = document.createElement("div");
        items.className = "dgs-nav-items";
        for (const item of group.items) {
          const a = document.createElement("a");
          a.href = withApi(item.href);
          a.textContent = item.label;
          if (item.newWindow) {
            a.target = "_blank";
            a.rel = "noopener noreferrer";
          }
          if (item.id === resolvedId) a.classList.add("active");
          items.appendChild(a);
        }
        section.appendChild(items);
      }
      nav.appendChild(section);
    }
  }

  function wireRailToggle(activeId) {
    const btn = document.getElementById("dgs-rail-toggle");
    if (!btn || btn.dataset.wired) return;
    btn.dataset.wired = "1";
    btn.dataset.activeId = activeId;
    btn.addEventListener("click", () => {
      setRailCollapsed(!document.body.classList.contains("dgs-rail-collapsed"));
      renderAppSidebar(btn.dataset.activeId || activeId);
    });
    document.addEventListener("click", (e) => {
      const fly = document.getElementById("dgs-nav-flyout");
      if (!fly || fly.hidden) return;
      if (fly.contains(e.target)) return;
      if (e.target.closest(".dgs-nav-group-head")) return;
      closeFlyout();
    });
  }

  function dashboardAssetUrl(file) {
    return new URL(`dashboard/assets/${file}`, window.location.href).href;
  }

  function loadDashboardBundle() {
    if (dashboardBundlePromise) return dashboardBundlePromise;

    if (isLocalDev()) {
      dashboardBundlePromise = import(/* @vite-ignore */ "http://localhost:5174/src/main.dgs.tsx")
        .then(() => {})
        .catch((err) => {
          dashboardBundlePromise = null;
          throw err;
        });
      return dashboardBundlePromise;
    }

    dashboardBundlePromise = new Promise((resolve, reject) => {
      if (!document.querySelector('link[data-dgs-dashboard-css]')) {
        const link = document.createElement("link");
        link.rel = "stylesheet";
        link.href = dashboardAssetUrl("dashboard.css");
        link.dataset.dgsDashboardCss = "1";
        link.onload = () => {};
        link.onerror = () => reject(new Error("Failed to load dashboard.css — run npm run build:dgsapp"));
        document.head.appendChild(link);
      }

      if (document.querySelector('script[data-dgs-dashboard-js]')) {
        resolve();
        return;
      }

      const script = document.createElement("script");
      script.type = "module";
      script.src = dashboardAssetUrl("dashboard.js");
      script.dataset.dgsDashboardJs = "1";
      script.onload = () => resolve();
      script.onerror = () => {
        dashboardBundlePromise = null;
        reject(new Error("Failed to load dashboard.js — run npm run build:dgsapp"));
      };
      document.head.appendChild(script);
    });

    return dashboardBundlePromise;
  }

  function renderDashboardSubnav(activeRoute) {
    const nav = document.getElementById("dgs-dashboard-nav");
    if (!nav) return;
    const route = activeRoute && String(activeRoute).startsWith("/") ? activeRoute : `/${activeRoute || "executive"}`;
    const group = dashboardGroupForRoute(route) || visibleDashboardGroups()[0];
    const items = visibleItemsInGroup(group);
    nav.hidden = false;
    nav.innerHTML = "";
    const v2 = document.body.classList.contains("dgs-dashboard-v2");
    const phone = window.matchMedia("(max-width: 640px)").matches;

    if (v2 && phone) {
      const sel = document.createElement("select");
      sel.className = "dgs-dashboard-view-select";
      sel.setAttribute("aria-label", "Dashboard views");
      for (const item of items) {
        const opt = document.createElement("option");
        opt.value = item.route;
        opt.textContent = navItemLabel(item);
        if (item.route === route) opt.selected = true;
        sel.appendChild(opt);
      }
      sel.addEventListener("change", () => setDashboardRoute(sel.value));
      nav.appendChild(sel);
      return;
    }

    for (const item of items) {
      const el = document.createElement(v2 ? "button" : "a");
      if (!v2) el.href = "#";
      el.type = v2 ? "button" : undefined;
      el.textContent = item.label;
      el.dataset.route = item.route;
      if (item.route === route) el.classList.add("active");
      el.addEventListener("click", (e) => {
        e.preventDefault();
        setDashboardRoute(item.route);
      });
      if (item.route === "/analyst" && analystOpenMonths > 0) {
        const badge = document.createElement("span");
        badge.className = "dgs-analyst-badge";
        badge.textContent = String(analystOpenMonths);
        badge.title = `${analystOpenMonths} month${analystOpenMonths === 1 ? "" : "s"} with open intake flags`;
        el.appendChild(badge);
      }
      if (item.route === "/commission" && commissionOpenMonths > 0) {
        const badge = document.createElement("span");
        badge.className = "dgs-analyst-badge";
        badge.textContent = String(commissionOpenMonths);
        badge.title = `${commissionOpenMonths} month${commissionOpenMonths === 1 ? "" : "s"} with open identification flags`;
        el.appendChild(badge);
      }
      if (item.route === "/theme-software" && themeSoftwareOpen > 0) {
        const badge = document.createElement("span");
        badge.className = "dgs-analyst-badge";
        badge.textContent = String(themeSoftwareOpen);
        badge.title = `${themeSoftwareOpen} open theme/software candidate${themeSoftwareOpen === 1 ? "" : "s"}`;
        el.appendChild(badge);
      }
      nav.appendChild(el);
    }
  }

  function setAnalystOpenMonths(n) {
    const next = Math.max(0, Number(n) || 0);
    if (next === analystOpenMonths) return;
    analystOpenMonths = next;
    renderDashboardSubnav(currentDashboardRoute());
  }

  function setCommissionOpenMonths(n) {
    const next = Math.max(0, Number(n) || 0);
    if (next === commissionOpenMonths) return;
    commissionOpenMonths = next;
    renderDashboardSubnav(currentDashboardRoute());
  }

  function setThemeSoftwareOpen(n) {
    const next = Math.max(0, Number(n) || 0);
    if (next === themeSoftwareOpen) return;
    themeSoftwareOpen = next;
    renderDashboardSubnav(currentDashboardRoute());
  }

  function currentDashboardRoute() {
    const view = new URLSearchParams(window.location.search).get("view") || "executive";
    return view.startsWith("/") ? view : `/${view}`;
  }

  function setDashboardRoute(route) {
    let normalized = route.startsWith("/") ? route : `/${route}`;
    const group = dashboardGroupForRoute(normalized) || visibleDashboardGroups()[0];
    const allowed = visibleItemsInGroup(group).map((item) => item.route);
    if (!allowed.includes(normalized)) {
      normalized = allowed[0] || "/executive";
    }
    renderDashboardSubnav(normalized);
    if (normalized === "/field") {
      const root = document.getElementById("dashboard-root");
      if (window.DGSField) DGSField.load(root);
      rememberDashboardView("field");
      return;
    }
    if (normalized === "/capacity") {
      const root = document.getElementById("dashboard-root");
      if (window.DGSCapacity) DGSCapacity.load(root);
      rememberDashboardView("capacity");
      return;
    }
    loadDashboardBundle()
      .then(() => {
        window.dispatchEvent(new CustomEvent("dgs-dashboard-route", { detail: normalized }));
      })
      .catch((err) => {
        const root = document.getElementById("dashboard-root");
        if (root) {
          root.innerHTML = `<p class="error-box">${String(err.message || err)}</p>`;
        }
      });

    rememberDashboardView(normalized);
  }

  function rememberDashboardView(view) {
    if (window.history.replaceState) {
      const u = new URL(window.location.href);
      u.searchParams.set("view", String(view).replace(/^\//, ""));
      window.history.replaceState({}, "", u.pathname + u.search);
    }
    refreshAppNav("dashboard");
  }

  function initDashboardPage() {
    const allowed = visibleDashboardNav();
    if (!allowed.length) {
      const nav = document.getElementById("dgs-dashboard-nav");
      const root = document.getElementById("dashboard-root");
      if (nav) nav.hidden = true;
      if (root) {
        root.innerHTML = '<p class="dgs-v2-pilot-note">No dashboard views for this account.</p>';
      }
      return;
    }
    const initial =
      "/" +
      (params.get("view") ||
        window.location.hash.replace(/^#\/?/, "") ||
        "executive");
    window.addEventListener("dgs-analyst-open-months", (e) => {
      setAnalystOpenMonths(e.detail);
    });
    window.addEventListener("dgs-commission-open-months", (e) => {
      setCommissionOpenMonths(e.detail);
    });
    window.addEventListener("dgs-theme-software-open", (e) => {
      setThemeSoftwareOpen(e.detail);
    });
    const phoneMq = window.matchMedia("(max-width: 640px)");
    const onPhoneNavMode = () => {
      const nav = document.getElementById("dgs-dashboard-nav");
      const active = nav?.querySelector(".active")?.getAttribute("data-route")
        || nav?.querySelector("select")?.value
        || initial;
      renderDashboardSubnav(active);
    };
    if (phoneMq.addEventListener) phoneMq.addEventListener("change", onPhoneNavMode);
    else if (phoneMq.addListener) phoneMq.addListener(onPhoneNavMode);
    renderDashboardSubnav(initial);
    setDashboardRoute(initial);
  }

  function optionLabel(person) {
    const name = person.name || person.email || person.employee_id;
    return person.role ? `${name} · ${person.role}` : name;
  }

  const DEV_VIEW_EXPANDED_KEY = "dgs_dev_view_expanded";

  function syncDevViewOffset(bar) {
    if (!bar) {
      document.documentElement.style.setProperty("--dgs-dev-view-h", "0px");
      return;
    }
    const expanded = bar.classList.contains("is-expanded");
    document.body.classList.toggle("dgs-dev-view-on", expanded);
    const height = expanded ? bar.offsetHeight : 0;
    document.documentElement.style.setProperty("--dgs-dev-view-h", `${height}px`);
  }

  function setDevViewExpanded(bar, expanded) {
    if (!bar) return;
    bar.classList.toggle("is-expanded", !!expanded);
    try {
      sessionStorage.setItem(DEV_VIEW_EXPANDED_KEY, expanded ? "1" : "0");
    } catch (_err) {
      /* ignore */
    }
    document.querySelectorAll("#dgs-dev-view-toggle, #dgs-mobile-dev-view").forEach((toggle) => {
      toggle.setAttribute("aria-expanded", expanded ? "true" : "false");
      toggle.classList.toggle("is-active", !!expanded);
    });
    syncDevViewOffset(bar);
  }

  function ensureDevViewToggle() {
    const account = document.getElementById("sidebar-account");
    const signOut = document.getElementById("btn-sign-out");
    if (!account || !signOut) return null;
    let actions = account.querySelector(".dgs-sidebar-account-actions");
    if (!actions) {
      actions = document.createElement("div");
      actions.className = "dgs-sidebar-account-actions";
      signOut.replaceWith(actions);
      actions.appendChild(signOut);
    }
    let toggle = document.getElementById("dgs-dev-view-toggle");
    if (!toggle) {
      toggle = document.createElement("button");
      toggle.type = "button";
      toggle.id = "dgs-dev-view-toggle";
      toggle.className = "dgs-sidebar-dev-view";
      toggle.setAttribute("aria-expanded", "false");
      toggle.setAttribute("aria-controls", "dgs-dev-view-panel");
      toggle.textContent = "Dev";
      actions.appendChild(toggle);
    }
    return toggle;
  }

  function preferredDevViewExpanded(current) {
    if (current && current.employee_id) return true;
    try {
      return sessionStorage.getItem(DEV_VIEW_EXPANDED_KEY) === "1";
    } catch (_err) {
      return false;
    }
  }

  async function renderDevView() {
    const existing = document.getElementById("dgs-dev-view");
    if (!window.DGSAuth || !DGSAuth.getCanViewAs || !DGSAuth.getCanViewAs()) {
      if (existing) existing.remove();
      document.getElementById("dgs-dev-view-toggle")?.remove();
      document.getElementById("dgs-mobile-dev-view")?.remove();
      document.body.classList.remove("dgs-dev-view-on");
      document.documentElement.style.setProperty("--dgs-dev-view-h", "0px");
      return;
    }
    const toggle = ensureDevViewToggle();
    let bar = existing;
    if (!bar) {
      bar = document.createElement("div");
      bar.id = "dgs-dev-view";
      bar.className = "dgs-dev-view";
      bar.innerHTML = `
        <div class="dgs-dev-view-panel" id="dgs-dev-view-panel">
          <span class="dgs-dev-view-kicker">Dev view</span>
          <label class="dgs-dev-view-field">
            <span class="dgs-dev-view-caption">View as</span>
            <select id="dgs-dev-view-select"></select>
          </label>
          <span class="dgs-dev-view-note" id="dgs-dev-view-note"></span>
          <button type="button" class="dgs-dev-view-hide" id="dgs-dev-view-hide">Hide</button>
        </div>
      `;
      document.body.prepend(bar);
      bar.querySelector("#dgs-dev-view-select").addEventListener("change", (event) => {
        DGSAuth.setViewAs(event.target.value);
      });
      bar.querySelector("#dgs-dev-view-hide").addEventListener("click", () => {
        setDevViewExpanded(bar, false);
      });
    }
    if (toggle && !toggle.dataset.dgsWired) {
      toggle.dataset.dgsWired = "1";
      toggle.addEventListener("click", () => {
        setDevViewExpanded(bar, !bar.classList.contains("is-expanded"));
      });
    }
    if (!bar.dataset.dgsOffsetWired) {
      bar.dataset.dgsOffsetWired = "1";
      window.addEventListener("resize", () => syncDevViewOffset(bar));
    }
    const select = bar.querySelector("#dgs-dev-view-select");
    const note = bar.querySelector("#dgs-dev-view-note");
    const current = DGSAuth.getViewAs && DGSAuth.getViewAs();
    const actor = DGSAuth.getUser && DGSAuth.getUser();
    const myself = (actor && actor.name) || "Myself";
    select.innerHTML = "";
    const mine = document.createElement("option");
    mine.value = "";
    mine.textContent = myself;
    select.appendChild(mine);
    if (current && current.employee_id) {
      const held = document.createElement("option");
      held.value = current.employee_id;
      held.textContent = optionLabel(current);
      held.selected = true;
      select.appendChild(held);
      note.textContent = "Read-only. Switch back to yourself to make changes.";
      bar.classList.add("is-previewing");
    } else {
      note.textContent = "";
      bar.classList.remove("is-previewing");
    }
    try {
      const res = await fetch(`${DGSAuth.apiBase()}/api/dev/view-as/directory`, {
        headers: DGSAuth.authHeaders(),
      });
      if (!res.ok) throw new Error("directory unavailable");
      const data = await res.json();
      const people = (data && data.employees) || [];
      const selected = select.value;
      select.innerHTML = "";
      select.appendChild(mine);
      people.forEach((person) => {
        const opt = document.createElement("option");
        opt.value = person.employee_id;
        opt.textContent = optionLabel(person);
        if (person.email) opt.title = person.email;
        select.appendChild(opt);
      });
      select.value = selected;
      if (select.value !== selected && current && current.employee_id) {
        const held = document.createElement("option");
        held.value = current.employee_id;
        held.textContent = optionLabel(current);
        select.appendChild(held);
        select.value = current.employee_id;
      }
    } catch (_err) {
      /* picker still has the current person; exit stays available */
    }
    setDevViewExpanded(bar, preferredDevViewExpanded(current));
  }

  async function boot(activeId, onReady) {
    if (window.DGSAuth && !(await DGSAuth.ensureAuth())) return;
    await renderDevView();
    // Rail collapse is desktop-only; mobile top nav hides the sidebar ≤900px.
    document.body.classList.toggle("dgs-rail-collapsed", isRailCollapsed());
    if (usesMobileTopNav()) {
      wireMobileTopNav(activeId);
      syncMobileTopNav(activeId);
    }
    revealActiveNavGroup(activeId);
    document.body.classList.toggle("dgs-hide-performance", !hasAreaRead("dgs_performance"));
    document.body.classList.toggle("dgs-hide-deals", !hasAreaRead("dgs_deals"));
    document.body.classList.toggle("dgs-hide-workbench", !hasAreaRead("dgs_projects_workbench"));
    renderAppSidebar(activeId);
    wireRailToggle(activeId);
    if (window.DGSAuth) DGSAuth.renderAccount();
    if (usesMobileTopNav()) syncMobileTopNav(activeId);
    if (!pageAccessAllowed(activeId)) {
      const preview = window.DGSAuth && DGSAuth.getViewAs && DGSAuth.getViewAs();
      showAccessDenied(
        preview && preview.name
          ? `${preview.name} does not have access to this area.`
          : undefined
      );
      return;
    }
    if (typeof onReady === "function") onReady();
  }

  /** Shared infinite scroll — Casinos first; reuse on other v2 lists. */
  function bindInfiniteScroll(root, opts) {
    const sentinel = opts && opts.sentinel;
    if (!root || !sentinel || typeof IntersectionObserver === "undefined") {
      return { disconnect() {} };
    }
    let busy = false;
    const io = new IntersectionObserver(
      async (entries) => {
        if (!entries.some((e) => e.isIntersecting)) return;
        if (busy || (opts.isBusy && opts.isBusy())) return;
        if (opts.hasMore && !opts.hasMore()) return;
        busy = true;
        try {
          if (typeof opts.loadMore === "function") await opts.loadMore();
        } finally {
          busy = false;
        }
      },
      { root, rootMargin: (opts && opts.rootMargin) || "240px", threshold: 0 }
    );
    io.observe(sentinel);
    return {
      disconnect() {
        io.disconnect();
      },
    };
  }

  window.DGS = {
    apiBase,
    withApi,
    renderAppSidebar,
    syncMobileTopNav,
    boot,
    initDashboardPage,
    setDashboardRoute,
    loadDashboardBundle,
    bindInfiniteScroll,
    hasAreaRead,
    hasAnyAreaRead,
    NAV_GROUPS,
  };
})();
