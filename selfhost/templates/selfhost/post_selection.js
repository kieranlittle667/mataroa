(() => {
    const form = document.getElementById('bulk-post-form');
    if (!form) return;
    const boxes = Array.from(form.querySelectorAll('input[name="posts"]'));
    const count = document.getElementById('selection-count');
    const update = () => {
        const selected = boxes.filter(box => box.checked).length;
        count.textContent = `${selected} ${selected === 1 ? 'post' : 'posts'} selected on this page.`;
    };
    document.getElementById('post-selection-controls').hidden = false;
    document.getElementById('select-page').addEventListener('click', () => {
        boxes.forEach(box => { box.checked = true; });
        update();
    });
    document.getElementById('clear-selection').addEventListener('click', () => {
        boxes.forEach(box => { box.checked = false; });
        update();
    });
    boxes.forEach(box => box.addEventListener('change', update));
    update();
})();
