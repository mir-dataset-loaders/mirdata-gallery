// The chart guide's annotation groups are closed until their headings are opened.
(() => {
    const guide = document.querySelector("#read-the-charts");
    const ending = guide?.querySelector("#instrument > .chart-guide-ending");
    if (guide && ending) guide.append(ending);

    const headings = document.querySelectorAll("#read-the-charts > section > h4");

    headings.forEach((heading) => {
        const section = heading.parentElement;
        const content = document.createElement("div");
        content.id = `${section.id}-content`;

        while (heading.nextSibling) {
            content.append(heading.nextSibling);
        }
        heading.after(content);
        content.hidden = true;

        const button = document.createElement("button");
        button.type = "button";
        button.className = "chart-group-toggle";
        button.textContent = heading.textContent;
        button.setAttribute("aria-expanded", "false");
        button.setAttribute("aria-controls", content.id);

        heading.replaceChildren(button);

        button.addEventListener("click", () => {
            const expanded = button.getAttribute("aria-expanded") !== "true";
            button.setAttribute("aria-expanded", String(expanded));
            content.hidden = !expanded;
        });
    });
})();
