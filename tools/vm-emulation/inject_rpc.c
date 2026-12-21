/* tiny nolibc injector: raw syscalls only, -nostdlib -static */
/* usage: r3j REG <name> | r3j SEND <name> <path> */
typedef unsigned long u64; typedef unsigned int u32;
static long sys(long n, long a, long b, long c) {
    long r; asm volatile("syscall" : "=a"(r) : "a"(n), "D"(a), "S"(b), "d"(c) : "rcx","r11","memory"); return r;
}
#define SYS_read 0
#define SYS_write 1
#define SYS_open 2
#define SYS_close 3
#define SYS_ioctl 16
#define SYS_exit 60
struct s24 { u64 a; u64 b; u32 c; u32 pad; };
static long slen(const char*s){ long n=0; while(s[n])n++; return n; }
static void puts_(const char*s){ long n=slen(s); sys(SYS_write,1,(long)s,n); }
static void putd(long v){ char b[24]; int i=23; b[i--]=0; if(!v)b[i--]='0'; int neg=v<0; if(neg)v=-v; while(v){b[i--]='0'+v%10;v/=10;} if(neg)b[i--]='-'; puts_(b+i+1); }
void go(long argc, char**argv);
__attribute__((naked)) void _start(void){
    asm volatile("mov 0(%rsp),%rdi; lea 8(%rsp),%rsi; and $-16,%rsp; call go");
}
void go(long argc, char**argv){
    if(argc<3){ puts_("usage: r3j REG name | SEND name path\n"); sys(SYS_exit,2,0,0); }
    puts_("argc="); putd(argc); puts_("\n");
    int fd=(int)sys(SYS_open,(long)"/dev/service_bus",2,0);
    if(fd<0){ puts_("open err\n"); sys(SYS_exit,1,0,0); }
    char*cmd=argv[1];
    struct s24 s; s.a=0;s.b=0;s.c=0;s.pad=0;
    if(cmd[0]=='R'){
        s.a=(u64)argv[2]; s.c=0;
        long r=sys(SYS_ioctl,fd,0xc0186201,(long)&s);
        puts_("REG rc="); putd(r); puts_("\n");
    } else {
        static char buf[65536];
        int f=(int)sys(SYS_open,(long)argv[3],0,0);
        if(f<0){ puts_("file err\n"); sys(SYS_exit,1,0,0); }
        long n=sys(SYS_read,f,(long)buf,65536); sys(SYS_close,f,0,0);
        if(n<0)n=0;
        s.a=(u64)argv[2]; s.b=(u64)buf; s.c=(u32)n;
        long r=sys(SYS_ioctl,fd,0xc0186203,(long)&s);
        puts_("SEND rc="); putd(r); puts_(" len="); putd(n); puts_("\n");
    }
    sys(SYS_close,fd,0,0);
    sys(SYS_exit,0,0,0);
}
