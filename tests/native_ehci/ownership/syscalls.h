/* SPDX-License-Identifier: GPL-3.0-only */
#ifndef ND_OWNERSHIP_SYSCALLS_H
#define ND_OWNERSHIP_SYSCALLS_H
#include "ipc.h"
s32 os_open(const char *, s32);
s32 os_close(s32);
s32 os_ioctl(s32, s32, void *, s32, void *, s32);
s32 os_ioctlv(s32, s32, s32, s32, ioctlv *);
s32 os_timer_now(s32);
s32 os_message_queue_receive(s32, void *, s32);
s32 os_message_queue_send(s32, u32, s32);
s32 os_message_queue_create(u32 *, u32);
s32 os_create_timer(s32, s32, s32, s32);
s32 os_restart_timer(s32, u32, s32);
s32 os_stop_timer(s32);
s32 os_get_thread_id(void);
s32 os_thread_get_priority(s32);
s32 os_thread_create(u32 (*entry)(void *), void *, void *, u32, s32, s32);
s32 os_thread_continue(s32);
void os_sync_after_write(void *, u32);
void os_sync_before_read(void *, u32);
#endif
