document.addEventListener("DOMContentLoaded", function () {
  const toggle = document.querySelector("[data-sidebar-toggle]");
  const sidebar = document.querySelector(".zv-sidebar");
  if (toggle && sidebar) {
    toggle.addEventListener("click", function () {
      sidebar.classList.toggle("show");
    });
    document.addEventListener("click", function (event) {
      if (
        window.innerWidth < 992 &&
        sidebar.classList.contains("show") &&
        !sidebar.contains(event.target) &&
        !toggle.contains(event.target)
      ) {
        sidebar.classList.remove("show");
      }
    });
  }

  document.querySelectorAll("form[data-confirm]").forEach(function (form) {
    form.addEventListener("submit", function (event) {
      if (!window.confirm(form.getAttribute("data-confirm"))) {
        event.preventDefault();
      }
    });
  });

  document.querySelectorAll("[data-auto-dismiss]").forEach(function (el) {
    window.setTimeout(function () {
      el.classList.remove("show");
    }, 5000);
  });

  document.querySelectorAll("textarea[data-autosize]").forEach(function (el) {
    el.style.height = "auto";
    el.style.height = el.scrollHeight + "px";
    el.addEventListener("input", function () {
      el.style.height = "auto";
      el.style.height = el.scrollHeight + "px";
    });
  });
});

  const inboxList = document.querySelector("[data-inbox-poll]");
  const messageFeed = document.querySelector("[data-message-feed]");
  const pollTarget = inboxList || messageFeed;
  if (pollTarget) {
    let polling = false;
    window.setInterval(function () {
      if (polling || document.hidden) {
        return;
      }
      polling = true;
      fetch(window.location.href, {
        headers: { "X-Requested-With": "XMLHttpRequest" },
        credentials: "same-origin",
      })
        .then(function (response) {
          return response.ok ? response.text() : "";
        })
        .then(function (html) {
          if (!html) {
            return;
          }
          const doc = new DOMParser().parseFromString(html, "text/html");
          if (inboxList) {
            const fresh = doc.querySelector("[data-inbox-poll]");
            if (fresh) {
              inboxList.innerHTML = fresh.innerHTML;
            }
          }
          if (messageFeed) {
            const freshFeed = doc.querySelector("[data-message-feed]");
            if (freshFeed) {
              const nearBottom =
                messageFeed.scrollHeight - messageFeed.scrollTop - messageFeed.clientHeight < 80;
              messageFeed.innerHTML = freshFeed.innerHTML;
              if (nearBottom) {
                messageFeed.scrollTop = messageFeed.scrollHeight;
              }
            }
          }
        })
        .catch(function () {})
        .finally(function () {
          polling = false;
        });
    }, 15000);
  }
