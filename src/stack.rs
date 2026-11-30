use std::cell::Cell;

const MARGIN: usize = 64 * 1024;

thread_local! {
    static LOWEST_ADDRESS: Cell<Option<usize>> = const { Cell::new(None) };
}

#[cfg(target_os = "linux")]
fn lowest_address() -> usize {
    unsafe {
        let mut attributes: libc::pthread_attr_t = std::mem::zeroed();
        if libc::pthread_getattr_np(libc::pthread_self(), &mut attributes) != 0 {
            return 0;
        }
        let mut address: *mut libc::c_void = std::ptr::null_mut();
        let mut size: libc::size_t = 0;
        let found = libc::pthread_attr_getstack(&attributes, &mut address, &mut size);
        libc::pthread_attr_destroy(&mut attributes);
        if found == 0 { address as usize } else { 0 }
    }
}

#[cfg(target_os = "macos")]
fn lowest_address() -> usize {
    unsafe {
        let thread = libc::pthread_self();
        libc::pthread_get_stackaddr_np(thread) as usize - libc::pthread_get_stacksize_np(thread)
    }
}

#[cfg(not(any(target_os = "linux", target_os = "macos")))]
fn lowest_address() -> usize {
    0
}

pub fn is_nearly_full() -> bool {
    let lowest = LOWEST_ADDRESS.with(|cell| match cell.get() {
        Some(lowest) => lowest,
        None => {
            let lowest = lowest_address();
            cell.set(Some(lowest));
            lowest
        }
    });
    let here = 0u8;
    let here = std::ptr::addr_of!(here) as usize;
    lowest != 0 && here < lowest + MARGIN
}
