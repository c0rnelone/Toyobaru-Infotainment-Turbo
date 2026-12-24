/*
 * appdoor.c — persistent app-install daemon for the Denso CP1 head unit (MVP).
 *
 * Build:  gcc -static -O2 -Wall -o appdoor appdoor.c
 *
 * Guest layout:  store /data/apps ; sticks /media/usb-* + /APPDOOR/apps/<pkg>/
 * Host testing:  appdoor --store /tmp/x/store --stick-root /tmp/x/media --once --dev-consent
 *
 * MVP scope (phase 2): ingest -> sha256 verify -> staging -> sha-bound approval
 * -> atomic commit (release dirs + fsync + manifest rename) -> boot purge/GC,
 * quota, sanitization, dedupe, DISABLE_ALL sentinel, log rotation.
 * Uninstall: release-bound consent -> manifest rename -> release dir removal.
 * Resources: RAM/CPU/disk snapshot in state/resources.json for the HMI.
 * Deferred to bake phase: signature enforcement (openssl verify), launcher
 * quarantine counters (launcher side), subprocess-timeout copies (alarm-bounded here).
 */
#define _GNU_SOURCE 1
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <ctype.h>
#include <stdarg.h>
#include <stdint.h>
#include <unistd.h>
#include <fcntl.h>
#include <dirent.h>
#include <errno.h>
#include <time.h>
#include <signal.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <sys/statvfs.h>
#include <sys/file.h>

#define STORE_CAP_MB_DEFAULT   200
#define RESERVE_MB_DEFAULT     256
#define MAX_PKG_MB_DEFAULT     100
#define MAX_FILE_MB_DEFAULT    50
#define LOG_MAX_BYTES          (256*1024)
#define DEDUPE_MAX             64
#define JSON_MAX               (64*1024)
#define MAX_FILES              64
#define MAX_APPS               32
#define PATH_MAX_LOCAL         512

static volatile sig_atomic_t g_alarm_hit = 0;
static void on_alarm(int s){ (void)s; g_alarm_hit = 1; }
static volatile sig_atomic_t g_stop = 0;
static void on_term(int s){ (void)s; g_stop = 1; }

/* ---------------- config ---------------- */
static char g_store[PATH_MAX_LOCAL] = "/data/apps";
static char g_stick_root[PATH_MAX_LOCAL] = "/media";
static int  g_once = 0;
static int  g_dev_consent = 0;
static int  g_require_sig = 0;
static char g_pubkey[PATH_MAX_LOCAL] = "/etc/appdoor/owner.pub";
static int  g_no_purge = 0;
static long g_store_cap_mb = STORE_CAP_MB_DEFAULT;
static long g_reserve_mb = RESERVE_MB_DEFAULT;
static long g_max_pkg_mb = MAX_PKG_MB_DEFAULT;
static long g_max_file_mb = MAX_FILE_MB_DEFAULT;
static long g_interval_min_ms = 2000, g_interval_max_ms = 30000;

/* ---------------- logging ---------------- */
static char g_logpath[PATH_MAX_LOCAL];
static void dlog(const char *fmt, ...) {
    va_list ap; char buf[1024];
    va_start(ap, fmt); vsnprintf(buf, sizeof buf, fmt, ap); va_end(ap);
    time_t t = time(NULL);
    struct tm tm; localtime_r(&t, &tm);
    char line[1200];
    int n = snprintf(line, sizeof line, "%04d-%02d-%02d %02d:%02d:%02d %s\n",
                     tm.tm_year+1900, tm.tm_mon+1, tm.tm_mday,
                     tm.tm_hour, tm.tm_min, tm.tm_sec, buf);
    fputs(line, stdout); fflush(stdout);
    FILE *f = fopen(g_logpath, "a");
    if (f) { fwrite(line, 1, n, f); fclose(f); }
}
static void rotate_log_if_needed(void) {
    struct stat st;
    if (stat(g_logpath, &st) == 0 && st.st_size > LOG_MAX_BYTES) {
        char old[PATH_MAX_LOCAL];
        snprintf(old, sizeof old, "%s.1", g_logpath);
        rename(g_logpath, old);
    }
}

/* ---------------- sha256 (public-domain style, self-contained) ---------------- */
typedef struct { uint32_t state[8]; uint64_t bitlen; unsigned char data[64]; size_t datalen; } sha256_ctx;
static const uint32_t K256[64] = {
0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2};
#define ROR(x,n) (((x)>>(n))|((x)<<(32-(n))))
static void sha256_transform(sha256_ctx *c, const unsigned char *blk) {
    uint32_t m[64], a,b,cc,d,e,f,g,h; size_t i;
    for (i=0;i<16;i++) m[i] = ((uint32_t)blk[i*4]<<24)|((uint32_t)blk[i*4+1]<<16)|((uint32_t)blk[i*4+2]<<8)|blk[i*4+3];
    for (i=16;i<64;i++) {
        uint32_t s0 = ROR(m[i-15],7)^ROR(m[i-15],18)^(m[i-15]>>3);
        uint32_t s1 = ROR(m[i-2],17)^ROR(m[i-2],19)^(m[i-2]>>10);
        m[i] = m[i-16]+s0+m[i-7]+s1;
    }
    a=c->state[0];b=c->state[1];cc=c->state[2];d=c->state[3];e=c->state[4];f=c->state[5];g=c->state[6];h=c->state[7];
    for (i=0;i<64;i++) {
        uint32_t S1 = ROR(e,6)^ROR(e,11)^ROR(e,25);
        uint32_t ch = (e&f)^((~e)&g);
        uint32_t t1 = h+S1+ch+K256[i]+m[i];
        uint32_t S0 = ROR(a,2)^ROR(a,13)^ROR(a,22);
        uint32_t maj = (a&b)^(a&cc)^(b&cc);
        uint32_t t2 = S0+maj;
        h=g; g=f; f=e; e=d+t1; d=cc; cc=b; b=a; a=t1+t2;
    }
    c->state[0]+=a;c->state[1]+=b;c->state[2]+=cc;c->state[3]+=d;
    c->state[4]+=e;c->state[5]+=f;c->state[6]+=g;c->state[7]+=h;
}
static void sha256_init(sha256_ctx *c){
    c->datalen=0; c->bitlen=0;
    c->state[0]=0x6a09e667;c->state[1]=0xbb67ae85;c->state[2]=0x3c6ef372;c->state[3]=0xa54ff53a;
    c->state[4]=0x510e527f;c->state[5]=0x9b05688c;c->state[6]=0x1f83d9ab;c->state[7]=0x5be0cd19;
}
static void sha256_update(sha256_ctx *c, const unsigned char *p, size_t len){
    for (size_t i=0;i<len;i++){
        c->data[c->datalen++]=p[i];
        if (c->datalen==64){ sha256_transform(c,c->data); c->bitlen+=512; c->datalen=0; }
    }
}
static void sha256_final(sha256_ctx *c, unsigned char out[32]){
    uint64_t bitlen = c->bitlen + (uint64_t)c->datalen*8;
    unsigned char pad = 0x80;
    sha256_update(c,&pad,1);
    pad = 0;
    while (c->datalen != 56) sha256_update(c,&pad,1);
    unsigned char lenbuf[8];
    for (int i=0;i<8;i++) lenbuf[i] = (unsigned char)(bitlen >> (56-8*i));
    /* update() above already transformed full blocks; append length without extra padding */
    for (int i=0;i<8;i++) c->data[56+i]=lenbuf[i];
    sha256_transform(c, c->data);
    for (int i=0;i<8;i++){
        out[i*4]   = (unsigned char)(c->state[i]>>24);
        out[i*4+1] = (unsigned char)(c->state[i]>>16);
        out[i*4+2] = (unsigned char)(c->state[i]>>8);
        out[i*4+3] = (unsigned char)(c->state[i]);
    }
}
static void sha256_hex(const unsigned char d[32], char out[65]){
    for (int i=0;i<32;i++) sprintf(out+i*2, "%02x", d[i]);
    out[64]=0;
}

/* ---------------- small helpers ---------------- */
static void trim(char *s){
    size_t n=strlen(s);
    while (n && isspace((unsigned char)s[n-1])) s[--n]=0;
    char *p=s; while (*p && isspace((unsigned char)*p)) { memmove(s,p+1,n-(p-s)); p=s; n=strlen(s);} 
}
static int fsync_path(const char *p){
    int fd=open(p,O_RDONLY|O_DIRECTORY); if (fd<0) return -1;
    int r=fsync(fd); close(fd); return r;
}
static int fsync_file(const char *p){
    int fd=open(p,O_RDONLY); if (fd<0) return -1;
    int r=fsync(fd); close(fd); return r;
}
static int mkdir_p(const char *path, mode_t mode){
    char tmp[PATH_MAX_LOCAL]; snprintf(tmp,sizeof tmp,"%s",path);
    size_t len=strlen(tmp);
    if (len && tmp[len-1]=='/') tmp[len-1]=0;
    for (char *p=tmp+1; *p; p++){
        if (*p=='/'){ *p=0; if (mkdir(tmp,mode)<0 && errno!=EEXIST) return -1; *p='/'; }
    }
    if (mkdir(tmp,mode)<0 && errno!=EEXIST) return -1;
    return 0;
}
static int rm_rf(const char *path){
    struct stat st;
    if (lstat(path,&st)<0) return errno==ENOENT?0:-1;
    if (S_ISDIR(st.st_mode)){
        DIR *d=opendir(path); if (!d) return -1;
        struct dirent *e;
        while ((e=readdir(d))){
            if (!strcmp(e->d_name,".")||!strcmp(e->d_name,"..")) continue;
            char sub[PATH_MAX_LOCAL]; snprintf(sub,sizeof sub,"%s/%s",path,e->d_name);
            rm_rf(sub);
        }
        closedir(d); return rmdir(path);
    }
    return unlink(path);
}
static void dir_of(const char *path, char *out, size_t cap){
    snprintf(out,cap,"%s",path);
    char *slash=strrchr(out,'/');
    if (slash){ if (slash==out) out[1]=0; else *slash=0; }
    else out[0]=0;
}

/* read whole small file (cap bytes) */
static char *read_file_cap(const char *path, long cap, long *out_len){
    int fd=open(path,O_RDONLY|O_NOFOLLOW); if (fd<0) return NULL;
    char *buf=malloc((size_t)cap+1); if (!buf){close(fd);return NULL;}
    long n=read(fd,buf,(size_t)cap); close(fd);
    if (n<0){ free(buf); return NULL; }
    buf[n]=0; if (out_len) *out_len=n; return buf;
}

/* copy with cap + sha256 + alarm-bounded loop */
static int copy_file_capped(const char *src, const char *dst, long max_bytes, char sha_hex[65]){
    g_alarm_hit=0;
    int sfd=open(src,O_RDONLY|O_NOFOLLOW); if (sfd<0) return -1;
    struct stat st; if (fstat(sfd,&st)<0 || !S_ISREG(st.st_mode)){ close(sfd); return -1; }
    if (st.st_size>max_bytes){ close(sfd); return -2; }
    int dfd=open(dst,O_WRONLY|O_CREAT|O_EXCL|O_NOFOLLOW,0644); if (dfd<0){ close(sfd); return -3; }
    sha256_ctx c; sha256_init(&c);
    static char buf[1024*1024];
    long total=0; int r=0;
    alarm(3);
    for (;;){
        if (g_alarm_hit){ r=-4; break; }
        ssize_t n=read(sfd,buf,sizeof buf);
        if (n<0){ if (errno==EINTR) continue; r=-5; break; }
        if (n==0) break;
        total+=n;
        if (total>max_bytes){ r=-2; break; }
        sha256_update(&c,(unsigned char*)buf,(size_t)n);
        ssize_t w=0;
        while (w<n){ ssize_t k=write(dfd,buf+w,n-w); if (k<0){ if(errno==EINTR)continue; r=-6; break;} w+=k; }
        if (r) break;
    }
    alarm(0);
    unsigned char dig[32]; sha256_final(&c,dig); sha256_hex(dig,sha_hex);
    close(sfd); close(dfd);
    if (r==0) fsync_file(dst);
    else { unlink(dst); }
    return r;
}

/* ---------------- minimal JSON ---------------- */
/* find "key" at top level of buf, return pointer just past the colon (value start) */
static const char *json_value(const char *buf, const char *key){
    char pat[80]; snprintf(pat,sizeof pat,"\"%s\"",key);
    const char *p=buf;
    while ((p=strstr(p,pat))!=NULL){
        const char *q=p+strlen(pat);
        while (*q && isspace((unsigned char)*q)) q++;
        if (*q==':') return q+1;
        p=q;
    }
    return NULL;
}
static int json_str(const char *buf, const char *key, char *out, size_t cap){
    const char *v=json_value(buf,key); if (!v) return 0;
    while (*v && isspace((unsigned char)*v)) v++;
    if (*v!='"') return 0;
    v++;
    size_t i=0;
    while (*v && *v!='"'){
        char ch=*v;
        if (ch=='\\' && v[1]){ v++; ch=*v; }
        if (i+1<cap) out[i++]=ch;
        v++;
    }
    out[i]=0;
    return *v=='"' ? 1 : 0;
}
typedef struct { char path[256]; char sha[65]; } jfile;
/* parse "files":[ {"path":...,"sha256":...}, ... ] */
static int json_files(const char *buf, jfile *out, int max){
    const char *arr=json_value(buf,"files"); if (!arr) return 0;
    while (*arr && isspace((unsigned char)*arr)) arr++;
    if (*arr!='[') return 0;
    arr++;
    int n=0;
    for (;;){
        while (*arr && (*arr==' '||*arr=='\t'||*arr=='\n'||*arr==','||*arr=='}')) { if (*arr=='}') return n; arr++; }
        if (*arr!='{') return n;
        /* find matching close brace (no nested objects expected) */
        const char *o=arr; int depth=0; const char *e=NULL; int inq=0;
        for (; *o; o++){
            if (*o=='"' && (o==arr || o[-1]!='\\')) inq=!inq;
            if (inq) continue;
            if (*o=='{') depth++;
            else if (*o=='}'){ depth--; if (!depth){ e=o; break; } }
        }
        if (!e) return n;
        char obj[4096]; size_t len=(size_t)(e-arr+1);
        if (len>=sizeof obj) len=sizeof obj-1;
        memcpy(obj,arr,len); obj[len]=0;
        if (n<max){
            out[n].path[0]=0; out[n].sha[0]=0;
            json_str(obj,"path",out[n].path,sizeof out[n].path);
            json_str(obj,"sha256",out[n].sha,sizeof out[n].sha);
            n++;
        }
        arr=e+1;
    }
}

/* ---------------- sanitization ---------------- */
static int valid_id(const char *s){
    size_t n=strlen(s);
    if (n<2||n>32) return 0;
    unsigned char c0=(unsigned char)s[0];
    if (!((c0>='a'&&c0<='z')||(c0>='0'&&c0<='9'))) return 0;
    for (size_t i=0;i<n;i++){
        unsigned char ch=(unsigned char)s[i];
        if (!((ch>='a'&&ch<='z')||(ch>='0'&&ch<='9')||ch=='_'||ch=='-')) return 0;
    }
    return 1;
}
static int valid_relpath(const char *s){
    size_t n=strlen(s);
    if (!n||n>255) return 0;
    if (s[0]=='/') return 0;
    const char *p=s;
    while (*p){
        const char *q=strchr(p,'/');
        size_t comp = q? (size_t)(q-p) : strlen(p);
        if (comp==0) return 0;                       /* empty or double slash */
        if (comp==2 && !memcmp(p,"..",2)) return 0;  /* dot-dot */
        for (size_t i=0;i<comp;i++){
            unsigned char ch=(unsigned char)p[i];
            if (!(isalnum(ch)||ch=='.'||ch=='_'||ch=='-'||ch=='+'||ch=='~')) return 0;
        }
        if (!q) break;
        p=q+1;
    }
    return 1;
}
/* Package folder name on the stick: a single path component with a safe charset.
   Rejects quotes and shell metacharacters so the name can never break out of the
   single-quoted openssl command built in ingest_package() (command injection). */
static int valid_pkgname(const char *s){
    size_t n=strlen(s);
    if (!n||n>128) return 0;
    if (n==1 && s[0]=='.') return 0;             /* "." */
    if (n==2 && !memcmp(s,"..",2)) return 0;     /* ".." */
    for (size_t i=0;i<n;i++){
        unsigned char ch=(unsigned char)s[i];
        if (!(isalnum(ch)||ch=='.'||ch=='_'||ch=='-'||ch=='+'||ch=='~')) return 0;
    }
    return 1;
}
static void sanitize_release(const char *ver, const char *sha8, char *out, size_t cap){
    size_t i=0;
    for (; ver[i] && i+9<cap; i++){
        unsigned char ch=(unsigned char)ver[i];
        out[i] = (isalnum(ch)||ch=='.'||ch=='_'||ch=='-') ? ch : '_';
    }
    out[i++]='-';
    snprintf(out+i,cap-i,"%s",sha8);
}

/* ---------------- manifest ---------------- */
typedef struct { char id[40]; char version[40]; char release[80]; char status[16]; char entry_sha[65]; long installed_at; } mapp;
typedef struct { int n; mapp apps[MAX_APPS]; } manifest;
static manifest g_man;
static manifest *g_mfr=NULL;

static int manifest_load(const char *path, manifest *m){
    m->n=0;
    char *buf=read_file_cap(path,JSON_MAX,NULL);
    if (!buf) return 0; /* no manifest yet: ok */
    const char *arr=json_value(buf,"apps");
    if (arr){
        while (*arr && isspace((unsigned char)*arr)) arr++;
        if (*arr=='['){
            arr++;
            for (;;){
                while (*arr && (*arr==' '||*arr=='\t'||*arr=='\n'||*arr==','||*arr=='}')){ if (*arr=='}') break; arr++; }
                if (*arr!='{') break;
                const char *o=arr; int depth=0; const char *e=NULL; int inq=0;
                for (;*o;o++){
                    if (*o=='"' && (o==arr||o[-1]!='\\')) inq=!inq;
                    if (inq) continue;
                    if (*o=='{') depth++;
                    else if (*o=='}'){ depth--; if (!depth){ e=o; break; } }
                }
                if (!e) break;
                char obj[2048]; size_t len=(size_t)(e-arr+1); if (len>=sizeof obj) len=sizeof obj-1;
                memcpy(obj,arr,len); obj[len]=0;
                if (m->n<MAX_APPS){
                    mapp *a=&m->apps[m->n++];
                    memset(a,0,sizeof *a);
                    json_str(obj,"id",a->id,sizeof a->id);
                    json_str(obj,"version",a->version,sizeof a->version);
                    json_str(obj,"release",a->release,sizeof a->release);
                    json_str(obj,"status",a->status,sizeof a->status);
                    json_str(obj,"entry_sha",a->entry_sha,sizeof a->entry_sha);
                    const char *t=json_value(obj,"installed_at");
                    if (t) a->installed_at=strtol(t,NULL,10);
                }
                arr=e+1;
            }
        }
    }
    free(buf);
    return 1;
}
static int manifest_save(const char *path, const manifest *m){
    char tmp[PATH_MAX_LOCAL]; snprintf(tmp,sizeof tmp,"%s.tmp",path);
    FILE *f=fopen(tmp,"w"); if (!f) return -1;
    fprintf(f,"{\n  \"schema_version\": 1,\n  \"apps\": [");
    for (int i=0;i<m->n;i++){
        const mapp *a=&m->apps[i];
        fprintf(f,"%s\n    {\"id\": \"%s\", \"version\": \"%s\", \"release\": \"%s\", \"status\": \"%s\", \"entry_sha\": \"%s\", \"installed_at\": %ld}",
                i?",":"", a->id,a->version,a->release,a->status,a->entry_sha,a->installed_at);
    }
    fprintf(f,"\n  ]\n}\n");
    if (fflush(f)!=0 || fsync(fileno(f))!=0){ fclose(f); unlink(tmp); return -1; }
    fclose(f);
    if (rename(tmp,path)<0){ unlink(tmp); return -1; }
    char d[PATH_MAX_LOCAL]; dir_of(path,d,sizeof d);
    return fsync_path(d);
}

/* ---------------- dedupe table ---------------- */
typedef struct { char mount[256]; char pkg[64]; char sha[65]; int state; char id[40]; } dedup_e;
/* state: 1=staged 2=installed 3=dismissed 4=rejected */
static dedup_e g_dedup[DEDUPE_MAX]; static int g_dedup_n=0;
static dedup_e *dedup_find(const char *mount,const char *pkg,const char *sha){
    for (int i=0;i<g_dedup_n;i++)
        if (!strcmp(g_dedup[i].mount,mount)&&!strcmp(g_dedup[i].pkg,pkg)&&!strcmp(g_dedup[i].sha,sha))
            return &g_dedup[i];
    return NULL;
}
static dedup_e *dedup_add(const char *mount,const char *pkg,const char *sha){
    dedup_e *e=dedup_find(mount,pkg,sha);
    if (e) return e;
    if (g_dedup_n>=DEDUPE_MAX){ /* evict first (FIFO) */ memmove(&g_dedup[0],&g_dedup[1],(DEDUPE_MAX-1)*sizeof(dedup_e)); g_dedup_n--; }
    e=&g_dedup[g_dedup_n++];
    snprintf(e->mount,sizeof e->mount,"%s",mount);
    snprintf(e->pkg,sizeof e->pkg,"%s",pkg);
    snprintf(e->sha,sizeof e->sha,"%s",sha);
    e->state=0;
    e->id[0]=0;
    return e;
}
/* Forget every package processed for an app id, so a stick that is still plugged
   offers it again (staged only: installing still needs a new consent). */
static void dedup_forget_id(const char *id){
    int n=0;
    for (int i=0;i<g_dedup_n;i++)
        if (strcmp(g_dedup[i].id,id)) g_dedup[n++]=g_dedup[i];
    g_dedup_n=n;
}

/* ---------------- store paths ---------------- */
static char P_inbox[PATH_MAX_LOCAL],P_staging[PATH_MAX_LOCAL],P_active[PATH_MAX_LOCAL];
static char P_requests[PATH_MAX_LOCAL],P_state[PATH_MAX_LOCAL],P_log[PATH_MAX_LOCAL],P_manifest[PATH_MAX_LOCAL];
static void setup_paths(void){
    snprintf(P_inbox,sizeof P_inbox,"%s/inbox",g_store);
    snprintf(P_staging,sizeof P_staging,"%s/staging",g_store);
    snprintf(P_active,sizeof P_active,"%s/active",g_store);
    snprintf(P_requests,sizeof P_requests,"%s/requests",g_store);
    snprintf(P_state,sizeof P_state,"%s/state",g_store);
    snprintf(P_log,sizeof P_log,"%s/log",g_store);
    snprintf(g_logpath,sizeof g_logpath,"%s/appdoor.log",P_log);
    snprintf(P_manifest,sizeof P_manifest,"%s/manifest.json",g_store);
}

/* ---------------- boot: purge + GC ---------------- */
static void purge_dir(const char *dir){
    DIR *d=opendir(dir); if (!d) return;
    struct dirent *e;
    while ((e=readdir(d))){
        if (!strcmp(e->d_name,".")||!strcmp(e->d_name,"..")) continue;
        char p[PATH_MAX_LOCAL]; snprintf(p,sizeof p,"%s/%s",dir,e->d_name);
        if (rm_rf(p)<0) dlog("WARN purge failed %s",p);
    }
    closedir(d);
}
static int manifest_has_release(const manifest *m,const char *id,const char *release){
    for (int i=0;i<m->n;i++)
        if (!strcmp(m->apps[i].id,id)&&!strcmp(m->apps[i].release,release)) return i;
    return -1;
}
static void boot_gc(manifest *m){
    if (!g_no_purge){ purge_dir(P_inbox); purge_dir(P_staging); }
    /* GC unreferenced releases under active/<id>/<release> */
    DIR *d=opendir(P_active);
    if (d){
        struct dirent *de;
        while ((de=readdir(d))){
            if (de->d_name[0]=='.') continue;
            char idir[PATH_MAX_LOCAL]; snprintf(idir,sizeof idir,"%s/%s",P_active,de->d_name);
            DIR *d2=opendir(idir); if (!d2) continue;
            struct dirent *re;
            while ((re=readdir(d2))){
                if (re->d_name[0]=='.') continue;
                char rdir[PATH_MAX_LOCAL]; snprintf(rdir,sizeof rdir,"%s/%s",idir,re->d_name);
                if (manifest_has_release(m,de->d_name,re->d_name)<0){
                    dlog("GC unreferenced release %s/%s",de->d_name,re->d_name);
                    if (rm_rf(rdir)<0) dlog("WARN GC rm failed %s",rdir);
                }
            }
            closedir(d2);
            DIR *chk=opendir(idir); int empty=1;
            if (chk){ struct dirent *x; while ((x=readdir(chk))){ if (x->d_name[0]!='.'){empty=0;break;} } closedir(chk); }
            if (empty) rmdir(idir);
        }
        closedir(d);
    }
    dlog("boot: inbox/staging purged, GC done, manifest apps=%d",m->n);
}

/* ---------------- ingestion ---------------- */
static long dir_total_size(const char *dir){
    long total=0;
    DIR *d=opendir(dir); if (!d) return -1;
    struct dirent *e;
    while ((e=readdir(d))){
        if (!strcmp(e->d_name,".")||!strcmp(e->d_name,"..")) continue;
        char p[PATH_MAX_LOCAL]; snprintf(p,sizeof p,"%s/%s",dir,e->d_name);
        struct stat st;
        if (lstat(p,&st)<0) return -1;
        if (S_ISDIR(st.st_mode)){ long s=dir_total_size(p); if (s<0) return -1; total+=s; }
        else if (S_ISREG(st.st_mode)) total+=st.st_size;
        else return -1; /* symlinks/other: refuse */
    }
    closedir(d);
    return total;
}

static int ingest_package(const char *stick_appdir, const char *pkgdir_name){
    char pkgdir[PATH_MAX_LOCAL], jsonp[PATH_MAX_LOCAL], sigp[PATH_MAX_LOCAL];
    if (!valid_pkgname(pkgdir_name)){
        dlog("REJECT: invalid package folder name (unsafe characters)");
        return -1;
    }
    snprintf(pkgdir,sizeof pkgdir,"%s/%s",stick_appdir,pkgdir_name);
    snprintf(jsonp,sizeof jsonp,"%s/install.json",pkgdir);
    snprintf(sigp,sizeof sigp,"%s/install.json.sig",pkgdir);

    char *jbuf=read_file_cap(jsonp,JSON_MAX,NULL);
    if (!jbuf){ dlog("REJECT %s: no readable install.json (%s)",pkgdir_name,strerror(errno)); return -1; }

    char id[40]={0}, version[40]={0}, entry[256]={0};
    json_str(jbuf,"id",id,sizeof id);
    json_str(jbuf,"version",version,sizeof version);
    json_str(jbuf,"entry",entry,sizeof entry);
    jfile files[MAX_FILES]; int nfiles=json_files(jbuf,files,MAX_FILES);

    if (!valid_id(id)){ dlog("REJECT %s: invalid id '%s'",pkgdir_name,id); free(jbuf); return -1; }
    if (!version[0]||!entry[0]){ dlog("REJECT %s: missing version/entry",pkgdir_name); free(jbuf); return -1; }
    if (nfiles<=0||nfiles>MAX_FILES){ dlog("REJECT %s: files[] count %d",pkgdir_name,nfiles); free(jbuf); return -1; }
    int entry_found=0;
    for (int i=0;i<nfiles;i++){
        if (!valid_relpath(files[i].path)||strlen(files[i].sha)!=64){
            dlog("REJECT %s: invalid files[%d] path '%s'",pkgdir_name,i,files[i].path); free(jbuf); return -1;
        }
        if (!strcmp(files[i].path,entry)) entry_found=1;
    }
    if (!entry_found){ dlog("REJECT %s: entry '%s' not in files[]",pkgdir_name,entry); free(jbuf); return -1; }

    /* sha of install.json (consent binding) */
    long jlen=strlen(jbuf);
    sha256_ctx c; sha256_init(&c); sha256_update(&c,(unsigned char*)jbuf,(size_t)jlen);
    unsigned char dig[32]; sha256_final(&c,dig); char sha_json[65]; sha256_hex(dig,sha_json);

    /* dedupe */
    dedup_e *dd=dedup_add(stick_appdir,pkgdir_name,sha_json);
    if (dd->state){ dlog("SKIP %s (state=%d, already processed)",pkgdir_name,dd->state); free(jbuf); return 0; }
    snprintf(dd->id,sizeof dd->id,"%s",id);

    /* already staged from a previous run (boot purge disabled)? */
    char stg_early[PATH_MAX_LOCAL]; snprintf(stg_early,sizeof stg_early,"%s/%s",P_staging,pkgdir_name);
    if (access(stg_early,F_OK)==0){ dlog("SKIP %s: already staged (awaiting consent)",pkgdir_name); free(jbuf); return 0; }

    /* manifest-aware skip: same version active, or older than active version */
    if (g_mfr){
        for (int i=0;i<g_mfr->n;i++){
            if (!strcmp(g_mfr->apps[i].id,id) && !strcmp(g_mfr->apps[i].status,"active")){
                int cmp=strverscmp(g_mfr->apps[i].version,version);
                if (cmp==0){ dlog("SKIP %s: id=%s version=%s already active",pkgdir_name,id,version); free(jbuf); return 0; }
                if (cmp>0){ dlog("SKIP %s: version %s older than active %s",pkgdir_name,version,g_mfr->apps[i].version); free(jbuf); return 0; }
            }
        }
    }

    /* signature (MVP: presence + optional openssl verify; enforcement at bake) */
    int has_sig = access(sigp,R_OK)==0;
    if (!has_sig && g_require_sig){ dlog("REJECT %s: missing install.json.sig (require-sig)",pkgdir_name); free(jbuf); return -1; }
    if (has_sig){
        if (access("/usr/bin/openssl",R_OK)==0){
            char cmd[4096];
            snprintf(cmd,sizeof cmd,"/usr/bin/openssl dgst -sha256 -verify '%s' -signature '%s' '%s' >/dev/null 2>&1",g_pubkey,sigp,jsonp);
            int rc=system(cmd);
            if (rc!=0){ dlog("REJECT %s: signature verify failed (rc=%d)",pkgdir_name,rc); free(jbuf); return -1; }
        } else {
            dlog("WARN %s: install.json.sig present but no openssl in image — verification deferred (MVP)",pkgdir_name);
        }
    } else {
        dlog("WARN %s: unsigned package accepted (MVP dev posture)",pkgdir_name);
    }

    /* quota */
    long pkg_size=dir_total_size(pkgdir);
    if (pkg_size<0){ dlog("REJECT %s: unreadable/oversized tree",pkgdir_name); free(jbuf); return -1; }
    struct statvfs sv;
    if (statvfs(g_store,&sv)==0){
        unsigned long long freeb=(unsigned long long)sv.f_bavail*sv.f_bsize;
        unsigned long long need=(unsigned long long)pkg_size*2 + (unsigned long long)g_reserve_mb*1024*1024;
        if (freeb<need){ dlog("REJECT %s: /data free %llu < need %llu",pkgdir_name,freeb,need); free(jbuf); return -1; }
    }
    if (pkg_size > (long)g_max_pkg_mb*1024*1024){ dlog("REJECT %s: package %ld > cap",pkgdir_name,pkg_size); free(jbuf); return -1; }

    /* copy -> inbox */
    char inbox_pkg[PATH_MAX_LOCAL]; snprintf(inbox_pkg,sizeof inbox_pkg,"%s/%s",P_inbox,pkgdir_name);
    if (mkdir_p(inbox_pkg,0755)<0){ dlog("REJECT %s: mkdir inbox failed",pkgdir_name); free(jbuf); return -1; }
    for (int i=0;i<nfiles;i++){
        char src[PATH_MAX_LOCAL],dst[PATH_MAX_LOCAL],sha[65];
        snprintf(src,sizeof src,"%s/%s",pkgdir,files[i].path);
        snprintf(dst,sizeof dst,"%s/%s",inbox_pkg,files[i].path);
        char *dirc=strdup(dst); char *slash=strrchr(dirc,'/'); if (slash) *slash=0; mkdir_p(dirc,0755); free(dirc);
        int rc=copy_file_capped(src,dst,(long)g_max_file_mb*1024*1024,sha);
        if (rc!=0){
            dlog("REJECT %s: copy %s failed rc=%d (%s)",pkgdir_name,files[i].path,rc,strerror(errno));
            rm_rf(inbox_pkg); dd->state=4; free(jbuf); return -1;
        }
        if (strcmp(sha,files[i].sha)){
            dlog("REJECT %s: sha256 mismatch %s (want %s got %s)",pkgdir_name,files[i].path,files[i].sha,sha);
            rm_rf(inbox_pkg); dd->state=4; free(jbuf); return -1;
        }
    }
    /* entry sha for manifest */
    char entry_sha[65]={0};
    for (int i=0;i<nfiles;i++) if (!strcmp(files[i].path,entry)) snprintf(entry_sha,sizeof entry_sha,"%s",files[i].sha);

    /* stage: rename + fsync */
    char stg_pkg[PATH_MAX_LOCAL]; snprintf(stg_pkg,sizeof stg_pkg,"%s/%s",P_staging,pkgdir_name);
    if (rename(inbox_pkg,stg_pkg)<0){
        dlog("REJECT %s: stage rename failed (%s)",pkgdir_name,strerror(errno));
        rm_rf(inbox_pkg); dd->state=4; free(jbuf); return -1;
    }
    fsync_path(P_staging);
    /* remember entry sha alongside: write small meta in staging dir */
    char metap[PATH_MAX_LOCAL]; snprintf(metap,sizeof metap,"%s/.appdoor-meta",stg_pkg);
    FILE *mf=fopen(metap,"w");
    if (mf){ fprintf(mf,"id=%s\nversion=%s\nentry=%s\nentry_sha=%s\ninstall_sha=%s\n",id,version,entry,entry_sha,sha_json); fclose(mf); fsync_file(metap); }
    dd->state=1;
    dlog("STAGED %s id=%s version=%s files=%d size=%ld sha_json=%s (awaiting consent)",pkgdir_name,id,version,nfiles,pkg_size,sha_json);
    free(jbuf);
    return 0;
}

/* ---------------- consent + commit ---------------- */
static int commit_package(const char *pkgdir_name){
    char stg[PATH_MAX_LOCAL]; snprintf(stg,sizeof stg,"%s/%s",P_staging,pkgdir_name);
    char metap[PATH_MAX_LOCAL]; snprintf(metap,sizeof metap,"%s/.appdoor-meta",stg);
    char *meta=read_file_cap(metap,4096,NULL);
    if (!meta){ dlog("COMMIT-FAIL %s: no meta",pkgdir_name); return -1; }
    char id[40]={0},version[40]={0},entry[256]={0},entry_sha[65]={0},install_sha[65]={0};
    struct { const char *k; char *v; size_t cap; } kv[]={{"id",id,sizeof id},{"version",version,sizeof version},{"entry",entry,sizeof entry},{"entry_sha",entry_sha,sizeof entry_sha},{"install_sha",install_sha,sizeof install_sha}};
    for (unsigned i=0;i<sizeof kv/sizeof kv[0];i++){
        char *p=meta;
        while (p){
            char *q=strstr(p,kv[i].k);
            if (!q) break;
            if ((q==meta||q[-1]=='\n') && q[strlen(kv[i].k)]=='='){
                q+=strlen(kv[i].k)+1;
                char *nl=strchr(q,'\n');
                size_t vlen = nl? (size_t)(nl-q) : strlen(q);
                while (vlen && q[vlen-1]=='\r') vlen--;
                if (vlen>=kv[i].cap) vlen=kv[i].cap-1;
                memcpy(kv[i].v,q,vlen); kv[i].v[vlen]=0;
                break;
            }
            p=q+1;
        }
    }
    free(meta);
    if (!id[0]||!version[0]||!entry[0]||!entry_sha[0]){ dlog("COMMIT-FAIL %s: meta incomplete",pkgdir_name); return -1; }

    char sha8[9]; snprintf(sha8,sizeof sha8,"%.8s",install_sha);
    char release[96]; sanitize_release(version,sha8,release,sizeof release);

    char idir[PATH_MAX_LOCAL],rdir[PATH_MAX_LOCAL];
    snprintf(idir,sizeof idir,"%s/%s",P_active,id);
    snprintf(rdir,sizeof rdir,"%s/%s",idir,release);
    if (access(rdir,F_OK)==0){ dlog("COMMIT-SKIP %s: release %s already active",pkgdir_name,release); return 0; }
    if (mkdir_p(idir,0755)<0){ dlog("COMMIT-FAIL %s: mkdir %s",pkgdir_name,idir); return -1; }
    if (rename(stg,rdir)<0){ dlog("COMMIT-FAIL %s: rename to release (%s)",pkgdir_name,strerror(errno)); return -1; }
    fsync_path(idir);

    /* manifest update: replace entry with same id (in-memory global, saved atomically) */
    manifest *m=g_mfr;
    if (!m){ dlog("COMMIT-FAIL %s: no manifest",pkgdir_name); return -1; }
    int slot=-1;
    for (int i=0;i<m->n;i++) if (!strcmp(m->apps[i].id,id)) { slot=i; break; }
    mapp *a;
    if (slot<0){
        if (m->n>=MAX_APPS){ dlog("COMMIT-FAIL %s: manifest full",pkgdir_name); return -1; }
        a=&m->apps[m->n++]; memset(a,0,sizeof *a);
    } else a=&m->apps[slot];
    snprintf(a->id,sizeof a->id,"%s",id);
    snprintf(a->version,sizeof a->version,"%s",version);
    snprintf(a->release,sizeof a->release,"%s",release);
    snprintf(a->status,sizeof a->status,"active");
    snprintf(a->entry_sha,sizeof a->entry_sha,"%s",entry_sha);
    a->installed_at=(long)time(NULL);
    if (manifest_save(P_manifest,m)<0){ dlog("COMMIT-FAIL %s: manifest save",pkgdir_name); return -1; }
    fsync_path(P_active);

    /* delete previous releases of same id (older than current) */
    DIR *d=opendir(idir);
    if (d){
        struct dirent *e;
        while ((e=readdir(d))){
            if (e->d_name[0]=='.') continue;
            if (strcmp(e->d_name,release)) {
                char old[PATH_MAX_LOCAL]; snprintf(old,sizeof old,"%s/%s",idir,e->d_name);
                dlog("COMMIT: removing old release %s",old);
                rm_rf(old);
            }
        }
        closedir(d);
    }
    fsync_path(idir); fsync_path(P_active);

    /* consume approval */
    char appr[PATH_MAX_LOCAL]; snprintf(appr,sizeof appr,"%s/%s.approve",P_requests,pkgdir_name);
    unlink(appr);

    /* mark dedupe installed */
    /* (state kept as staged in-table; harmless: manifest is source of truth) */
    dlog("COMMITTED %s -> active/%s/%s (manifest apps=%d)",pkgdir_name,id,release,m->n);
    return 0;
}

static void consent_pass(int dev_consent){
    DIR *d=opendir(P_staging); if (!d) return;
    struct dirent *e;
    char names[64][64]; int nn=0;
    while ((e=readdir(d)) && nn<64){
        if (e->d_name[0]=='.') continue;
        snprintf(names[nn],sizeof names[nn],"%s",e->d_name); nn++;
    }
    closedir(d);
    for (int i=0;i<nn;i++){
        char stg[PATH_MAX_LOCAL]; snprintf(stg,sizeof stg,"%s/%s",P_staging,names[i]);
        struct stat st; if (stat(stg,&st)<0||!S_ISDIR(st.st_mode)) continue;
        char metap[PATH_MAX_LOCAL]; snprintf(metap,sizeof metap,"%s/.appdoor-meta",stg);
        char *meta=read_file_cap(metap,4096,NULL);
        char *is=strstr(meta?meta:"","install_sha=");
        char install_sha[65]={0};
        if (is){ snprintf(install_sha,sizeof install_sha,"%.64s",is+12); }
        free(meta);
        int approved=0;
        if (dev_consent){ approved=1; dlog("DEV-CONSENT %s (auto)",names[i]); }
        else {
            char appr[PATH_MAX_LOCAL]; snprintf(appr,sizeof appr,"%s/%s.approve",P_requests,names[i]);
            char *body=read_file_cap(appr,256,NULL);
            if (body){
                trim(body);
                if (!strcmp(body,install_sha)){ approved=1; dlog("CONSENT %s: approval matches install sha",names[i]); }
                else { dlog("REJECT %s: approval sha mismatch (want %s got %s)",names[i],install_sha,body); unlink(appr); }
                free(body);
            }
        }
        if (approved) commit_package(names[i]);
    }
}

/* ---------------- uninstall ---------------- */
/* Consent file requests/<id>.uninstall, body = the release the user saw. The
   manifest rename is the commit point: a crash before the release dir is gone
   leaves an unreferenced release, which boot_gc reclaims. */
static int uninstall_app(const char *id, const char *consented_release){
    manifest *m=g_mfr;
    if (!m) return -1;
    int slot=-1;
    for (int i=0;i<m->n;i++) if (!strcmp(m->apps[i].id,id)) { slot=i; break; }
    if (slot<0){ dlog("REJECT uninstall %s: not installed",id); return -1; }
    char release[80]; snprintf(release,sizeof release,"%s",m->apps[slot].release);
    if (strcmp(release,consented_release)){
        dlog("REJECT uninstall %s: release mismatch (active %s, consented %s)",id,release,consented_release);
        return -1;
    }
    /* never build an rm_rf path from an empty or unsafe component */
    if (!valid_pkgname(release)){ dlog("REJECT uninstall %s: unsafe release name",id); return -1; }

    mapp removed=m->apps[slot];
    memmove(&m->apps[slot],&m->apps[slot+1],(size_t)(m->n-slot-1)*sizeof(mapp));
    m->n--;
    if (manifest_save(P_manifest,m)<0){
        memmove(&m->apps[slot+1],&m->apps[slot],(size_t)(m->n-slot)*sizeof(mapp));
        m->apps[slot]=removed; m->n++;
        dlog("UNINSTALL-FAIL %s: manifest save",id);
        return -1;
    }
    char idir[PATH_MAX_LOCAL],rdir[PATH_MAX_LOCAL];
    snprintf(idir,sizeof idir,"%s/%s",P_active,id);
    snprintf(rdir,sizeof rdir,"%s/%s",idir,release);
    if (rm_rf(rdir)<0) dlog("WARN uninstall rm failed %s (boot GC will retry)",rdir);
    fsync_path(idir);
    rmdir(idir); /* only succeeds when empty */
    fsync_path(P_active);
    dedup_forget_id(id);
    dlog("UNINSTALLED %s release=%s (manifest apps=%d)",id,release,m->n);
    return 0;
}

static void uninstall_pass(void){
    DIR *d=opendir(P_requests); if (!d) return;
    struct dirent *e;
    char names[MAX_APPS][64]; int nn=0;
    const char *suffix=".uninstall"; size_t sl=strlen(suffix);
    while ((e=readdir(d)) && nn<MAX_APPS){
        size_t len=strlen(e->d_name);
        if (e->d_name[0]=='.'||len<=sl||len>=sizeof names[0]) continue;
        if (strcmp(e->d_name+len-sl,suffix)) continue;
        snprintf(names[nn],sizeof names[nn],"%s",e->d_name); nn++;
    }
    closedir(d);
    for (int i=0;i<nn;i++){
        char reqp[PATH_MAX_LOCAL]; snprintf(reqp,sizeof reqp,"%s/%s",P_requests,names[i]);
        char id[64]; snprintf(id,sizeof id,"%.*s",(int)(strlen(names[i])-sl),names[i]);
        char *body=read_file_cap(reqp,256,NULL);
        if (body){
            trim(body);
            if (!valid_id(id)) dlog("REJECT uninstall: invalid app id in request name");
            else uninstall_app(id,body);
            free(body);
        } else dlog("REJECT uninstall: unreadable request");
        unlink(reqp); /* one-shot: applied or rejected */
    }
}

/* ---------------- resources snapshot ---------------- */
/* The HMI sandbox cannot read /proc, so the daemon publishes the figures in
   state/resources.json. A value of -1 means "could not be read". */
static int read_cpu_times(unsigned long long *total, unsigned long long *idle){
    FILE *f=fopen("/proc/stat","r"); if (!f) return -1;
    unsigned long long v[8]={0};
    int n=fscanf(f,"cpu %llu %llu %llu %llu %llu %llu %llu %llu",
                 &v[0],&v[1],&v[2],&v[3],&v[4],&v[5],&v[6],&v[7]);
    fclose(f);
    if (n<4) return -1;
    *total=0; for (int i=0;i<8;i++) *total+=v[i];
    *idle=v[3]+v[4]; /* idle + iowait */
    return 0;
}
/* busy share since the previous call (first call: over a 200 ms sample) */
static int cpu_percent(void){
    static unsigned long long prev_total=0, prev_idle=0;
    static int last=-1;
    unsigned long long total,idle;
    if (!prev_total){
        if (read_cpu_times(&prev_total,&prev_idle)<0) return -1;
        struct timespec ts={0,200*1000000L}; nanosleep(&ts,NULL);
    }
    if (read_cpu_times(&total,&idle)<0) return -1;
    if (total<=prev_total) return last; /* no tick elapsed */
    unsigned long long dt=total-prev_total;
    unsigned long long di=idle>prev_idle ? idle-prev_idle : 0;
    if (di>dt) di=dt;
    prev_total=total; prev_idle=idle;
    last=(int)(((dt-di)*100+dt/2)/dt);
    return last;
}
static void read_meminfo(long long *total_kb, long long *avail_kb){
    *total_kb=-1; *avail_kb=-1;
    FILE *f=fopen("/proc/meminfo","r"); if (!f) return;
    char line[128]; long long fr=-1,bu=-1,ca=-1,v;
    while (fgets(line,sizeof line,f)){
        if (sscanf(line,"MemTotal: %lld",&v)==1) *total_kb=v;
        else if (sscanf(line,"MemAvailable: %lld",&v)==1) *avail_kb=v;
        else if (sscanf(line,"MemFree: %lld",&v)==1) fr=v;
        else if (sscanf(line,"Buffers: %lld",&v)==1) bu=v;
        else if (sscanf(line,"Cached: %lld",&v)==1) ca=v;
    }
    fclose(f);
    if (*avail_kb<0 && fr>=0 && bu>=0 && ca>=0) *avail_kb=fr+bu+ca; /* pre-3.14 kernels */
}
static void write_resources(void){
    long long mt,ma; read_meminfo(&mt,&ma);
    long long dt=-1,du=-1,df=-1;
    struct statvfs sv;
    if (statvfs(g_store,&sv)==0){ /* filesystem that holds the store (/data) */
        unsigned long long bs=sv.f_frsize?sv.f_frsize:sv.f_bsize;
        dt=(long long)((unsigned long long)sv.f_blocks*bs/1024);
        du=(long long)((unsigned long long)(sv.f_blocks-sv.f_bfree)*bs/1024);
        df=(long long)((unsigned long long)sv.f_bavail*bs/1024);
    }
    int cpu=cpu_percent();
    char path[PATH_MAX_LOCAL],tmp[PATH_MAX_LOCAL];
    snprintf(path,sizeof path,"%s/resources.json",P_state);
    snprintf(tmp,sizeof tmp,"%s/resources.json.tmp",P_state);
    FILE *f=fopen(tmp,"w"); if (!f) return;
    fprintf(f,"{\"schema_version\": 1, \"ts\": %lld, \"mem_total_kb\": %lld, \"mem_available_kb\": %lld, "
              "\"cpu_pct\": %d, \"disk_total_kb\": %lld, \"disk_used_kb\": %lld, \"disk_free_kb\": %lld}\n",
              (long long)time(NULL),mt,ma,cpu,dt,du,df);
    /* no fsync: volatile telemetry, rewritten every pass (spare the flash) */
    int bad=ferror(f);
    if (fclose(f)!=0 || bad || rename(tmp,path)<0) unlink(tmp);
}

/* ---------------- stick scan ---------------- */
static int scan_sticks(void){
    int found=0;
    DIR *root=opendir(g_stick_root); if (!root) return 0;
    struct dirent *e;
    while ((e=readdir(root))){
        if (e->d_name[0]=='.') continue;
        if (strncmp(e->d_name,"usb-",4)!=0) continue;
        char mount[PATH_MAX_LOCAL]; snprintf(mount,sizeof mount,"%s/%s",g_stick_root,e->d_name);
        struct stat st; if (stat(mount,&st)<0||!S_ISDIR(st.st_mode)) continue;
        char appdir[PATH_MAX_LOCAL]; snprintf(appdir,sizeof appdir,"%s/APPDOOR",mount);
        if (access(appdir,F_OK)!=0) continue;
        found=1;
        /* DISABLE_ALL sentinel */
        char dis[PATH_MAX_LOCAL]; snprintf(dis,sizeof dis,"%s/DISABLE_ALL",appdir);
        if (access(dis,R_OK)==0){
            char sm[PATH_MAX_LOCAL]; snprintf(sm,sizeof sm,"%s/SAFE_MODE",P_state);
            if (access(sm,F_OK)!=0){ FILE *f=fopen(sm,"w"); if (f){fprintf(f,"triggered by %s\n",dis);fclose(f);fsync_file(sm);} dlog("SAFE_MODE triggered by %s",dis); }
        }
        char apps[PATH_MAX_LOCAL]; snprintf(apps,sizeof apps,"%s/apps",appdir);
        DIR *ad=opendir(apps); if (!ad) continue;
        struct dirent *pe;
        char pkgs[64][64]; int np=0;
        while ((pe=readdir(ad)) && np<64){
            if (pe->d_name[0]=='.') continue;
            char pp[PATH_MAX_LOCAL]; snprintf(pp,sizeof pp,"%s/%s",apps,pe->d_name);
            struct stat ps; if (stat(pp,&ps)<0||!S_ISDIR(ps.st_mode)) continue;
            snprintf(pkgs[np],sizeof pkgs[np],"%s",pe->d_name); np++;
        }
        closedir(ad);
        for (int i=0;i<np;i++) ingest_package(apps,pkgs[i]);
    }
    closedir(root);
    return found;
}

/* ---------------- store total (cap check) ---------------- */
static void enforce_store_cap(void){
    long total=0;
    DIR *d=opendir(P_active); if (!d) return;
    struct dirent *e;
    while ((e=readdir(d))){
        if (e->d_name[0]=='.') continue;
        char p[PATH_MAX_LOCAL]; snprintf(p,sizeof p,"%s/%s",P_active,e->d_name);
        long s=dir_total_size(p); if (s>0) total+=s;
    }
    closedir(d);
    if (total > (long)g_store_cap_mb*1024*1024)
        dlog("WARN store total %ld exceeds cap %ld MB (cleanup manual)",total,g_store_cap_mb);
}

/* ---------------- main ---------------- */
static void usage(const char *p){
    fprintf(stderr,
      "usage: %s [--store DIR] [--stick-root DIR] [--once] [--dev-consent] [--require-sig] [--pubkey FILE]\n"
      "          [--store-cap-mb N] [--reserve-mb N] [--max-pkg-mb N] [--max-file-mb N]\n"
      "          [--interval-min-ms N] [--interval-max-ms N]\n",p);
}
int main(int argc,char **argv){
    for (int i=1;i<argc;i++){
        if (!strcmp(argv[i],"--store")&&i+1<argc) snprintf(g_store,sizeof g_store,"%s",argv[++i]);
        else if (!strcmp(argv[i],"--stick-root")&&i+1<argc) snprintf(g_stick_root,sizeof g_stick_root,"%s",argv[++i]);
        else if (!strcmp(argv[i],"--once")) g_once=1;
        else if (!strcmp(argv[i],"--dev-consent")) g_dev_consent=1;
        else if (!strcmp(argv[i],"--require-sig")) g_require_sig=1;
        else if (!strcmp(argv[i],"--pubkey")&&i+1<argc) snprintf(g_pubkey,sizeof g_pubkey,"%s",argv[++i]);
        else if (!strcmp(argv[i],"--no-boot-purge")) g_no_purge=1;
        else if (!strcmp(argv[i],"--store-cap-mb")&&i+1<argc) g_store_cap_mb=strtol(argv[++i],NULL,10);
        else if (!strcmp(argv[i],"--reserve-mb")&&i+1<argc) g_reserve_mb=strtol(argv[++i],NULL,10);
        else if (!strcmp(argv[i],"--max-pkg-mb")&&i+1<argc) g_max_pkg_mb=strtol(argv[++i],NULL,10);
        else if (!strcmp(argv[i],"--max-file-mb")&&i+1<argc) g_max_file_mb=strtol(argv[++i],NULL,10);
        else if (!strcmp(argv[i],"--interval-min-ms")&&i+1<argc) g_interval_min_ms=strtol(argv[++i],NULL,10);
        else if (!strcmp(argv[i],"--interval-max-ms")&&i+1<argc) g_interval_max_ms=strtol(argv[++i],NULL,10);
        else { usage(argv[0]); return 2; }
    }
    signal(SIGPIPE,SIG_IGN);
    signal(SIGTERM,on_term); signal(SIGINT,on_term);
    signal(SIGALRM,on_alarm);

    setup_paths();
    /* store tree */
    mkdir_p(g_store,0755);
    mkdir_p(P_inbox,0755); mkdir_p(P_staging,0755); mkdir_p(P_active,0755);
    mkdir_p(P_requests,0777); mkdir_p(P_state,0755); mkdir_p(P_log,0755);

    /* single instance */
    char lockp[PATH_MAX_LOCAL]; snprintf(lockp,sizeof lockp,"%s/.lock",g_store);
    int lfd=open(lockp,O_RDWR|O_CREAT,0644);
    if (lfd<0){ dlog("FATAL cannot open lock %s (%s)",lockp,strerror(errno)); return 1; }
    if (flock(lfd,LOCK_EX|LOCK_NB)<0){ dlog("FATAL another appdoor holds %s",lockp); return 1; }

    dlog("appdoor MVP start store=%s stick_root=%s once=%d dev=%d",g_store,g_stick_root,g_once,g_dev_consent);

    manifest_load(P_manifest,&g_man);
    g_mfr=&g_man;
    boot_gc(&g_man);

    long interval=g_interval_min_ms;
    for (;;){
        if (g_stop) break;
        uninstall_pass();
        scan_sticks();
        consent_pass(g_dev_consent);
        enforce_store_cap();
        write_resources();
        rotate_log_if_needed();
        if (g_once) break;
        struct timespec ts; ts.tv_sec=interval/1000; ts.tv_nsec=(interval%1000)*1000000L;
        nanosleep(&ts,NULL);
        interval*=2; if (interval>g_interval_max_ms) interval=g_interval_max_ms;
    }
    dlog("appdoor exit");
    return 0;
}