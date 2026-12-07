frappe.ui.form.on("Letter Head Designer", {
    refresh(frm) {
        frm.trigger("show_template_gallery");
        frm.add_custom_button(__("Preview"), async () => {
            const { message: html } = await frappe.call({
                method: "thunder_desk.thunder_desk.doctype.letter_head_designer.letter_head_designer.get_preview",
                args: { design: frm.doc },
                freeze: true,
                freeze_message: __("Preparing preview"),
            });

            let sample;
            const preview = new frappe.ui.Dialog({
                title: __("Letter Head Preview"),
                size: "extra-large",
                fields: [
                    {
                        fieldname: "sample_body",
                        fieldtype: "Check",
                        label: __("Show sample letter text"),
                        change() {
                            if (sample) {
                                sample.hidden = !this.get_value();
                            }
                        },
                    },
                    { fieldname: "page", fieldtype: "HTML" },
                ],
            });

            const frame = document.createElement("iframe");
            frame.title = __("A4 Letter Head Preview");
            frame.style.cssText = "display: block; width: 100%; height: 70vh; border: 0;";
            frame.setAttribute("sandbox", "allow-same-origin");

            frame.addEventListener("load", () => {
                sample = frame.contentDocument.querySelector("article");
                if (sample) {
                    sample.textContent = [
                        __("Dear Customer,"),
                        __("Thank you for your inquiry. Please find our quotation attached."),
                        __("Kind regards"),
                    ].join("\n\n");
                    sample.hidden = !preview.get_value("sample_body");
                }
            });
            frame.srcdoc = html;
            preview.get_field("page").$wrapper.append(frame);
            preview.show();
        });
    },

    async show_template_gallery(frm) {
        const wrapper = frm.get_field("template_gallery")?.$wrapper[0];
        if (!wrapper) return;

        if (!frm.template_gallery_request) {
            frm.template_gallery_request = Promise.all([
                frappe.call({
                    method: "thunder_desk.thunder_desk.doctype.letter_head_designer.letter_head_designer.get_template_gallery",
                }),
                frappe.require("/assets/thunder_desk/css/letter_head_gallery.css"),
            ]);
        }

        let gallery;
        try {
            const [{ message }] = await frm.template_gallery_request;
            gallery = message;
        } catch {
            frm.template_gallery_request = null;
            return;
        }
        if (!gallery?.previews.length) return;

        if (!wrapper.querySelector(".thunder-letter-head-gallery")) {
            const styles = document.createElement("style");
            styles.textContent = gallery.css;
            const grid = document.createElement("div");
            grid.className = "thunder-letter-head-gallery";
            grid.setAttribute("role", "group");
            grid.setAttribute("aria-label", __("Design Template"));

            for (const { name, header, footer } of gallery.previews) {
                const card = document.createElement("div");
                card.className = "template-card";
                const thumbnail = document.createElement("div");
                thumbnail.className = "template-thumbnail";
                thumbnail.setAttribute("aria-hidden", "true");
                thumbnail.innerHTML = `
                    <div class="template-sheet">
                        ${header}
                        <div class="template-paper-body"></div>
                        ${footer}
                    </div>
                `;
                const button = document.createElement("button");
                button.type = "button";
                button.dataset.template = name;
                button.textContent = __(name);
                button.addEventListener("click", () => frm.set_value("template_style", name));
                card.append(thumbnail, button);
                grid.append(card);
            }

            wrapper.replaceChildren(styles, grid);
        }

        frm.toggle_display("template_style", false);
        frm.trigger("template_style");
    },

    template_style(frm) {
        const wrapper = frm.get_field("template_gallery")?.$wrapper[0];
        if (!wrapper) return;

        const canChange = !frm.read_only && frm.has_perm(frm.is_new() ? "create" : "write");
        for (const button of wrapper.querySelectorAll("button[data-template]")) {
            button.setAttribute("aria-pressed", String(button.dataset.template === frm.doc.template_style));
            button.disabled = !canChange;
        }
    },
});
