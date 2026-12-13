/* Progressive tag search. Native checkboxes remain the submitted source of truth. */
(() => {
    "use strict";
    const controls = document.getElementById("tag-search-controls");
    const search = document.getElementById("tag-search");
    const clear = document.getElementById("tag-search-clear");
    const status = document.getElementById("tag-search-status");
    const list = document.getElementById("id_tags");
    if (!controls || !search || !clear || !status || !list) return;

    const normalize = (value) => value.normalize("NFKC").toLowerCase().trim();
    const entries = Array.from(list.children).map((row) => ({
        row,
        checkbox: row.querySelector('input[type="checkbox"]'),
        name: normalize(row.textContent),
    })).filter((entry) => entry.checkbox);
    if (!entries.length) return;

    const update = () => {
        const query = normalize(search.value);
        let matches = 0;
        let selected = 0;
        for (const entry of entries) {
            const match = !query || entry.name.includes(query);
            if (match) matches += 1;
            if (entry.checkbox.checked) selected += 1;
            // Never disable/remove inputs. Keep selected and focused options visible.
            const hide = !match && !entry.checkbox.checked && !entry.row.contains(document.activeElement);
            if (entry.row.hidden !== hide) entry.row.hidden = hide;
        }
        const found = query
            ? `${matches} matching ${matches === 1 ? "tag" : "tags"}.`
            : `${entries.length} ${entries.length === 1 ? "tag" : "tags"}.`;
        const message = `${found} ${selected} selected. Selected tags remain visible.`;
        // Rewriting identical text can make screen readers repeat it on every Tab.
        if (status.textContent !== message) status.textContent = message;
        clear.disabled = search.value.length === 0;
    };
    const clearSearch = () => {
        search.value = "";
        search.focus();
        update();
    };
    search.addEventListener("input", update);
    search.addEventListener("keydown", (event) => {
        // Searching must not accidentally submit/publish the post.
        if (event.key === "Enter") event.preventDefault();
        if (event.key === "Escape") {
            event.preventDefault();
            clearSearch();
        }
    });
    clear.addEventListener("click", clearSearch);
    list.addEventListener("change", update);
    list.addEventListener("focusout", () => queueMicrotask(update));
    list.closest("form")?.addEventListener("reset", () => setTimeout(update, 0));
    controls.hidden = false;
    update();
})();
