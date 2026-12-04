private static final double WARM7=1000, END7=10000, WINDOW7=END7-WARM7;
private static final double NEVER7=Double.POSITIVE_INFINITY;

private static final class Config7 {
    final int seed, servers, buffer, rule, upper, threshold;
    final double rate, quantum, scale, mix, net, mtbf, mttr, sw;
    Config7(int seed,double rate,int servers,int buffer,int rule,double quantum,double scale,
            double mix,double net,int upper,int threshold,double mtbf,double mttr,double sw) {
        this.seed=seed; this.rate=rate; this.servers=servers; this.buffer=buffer; this.rule=rule;
        this.quantum=quantum; this.scale=scale; this.mix=mix; this.net=net;
        this.upper=upper; this.threshold=threshold; this.mtbf=mtbf; this.mttr=mttr; this.sw=sw;
    }
}

private static final class Job7 {
    double arrival, queuedAt, work, remaining, wait, request, response, started, duration;
    double processing, networkStart, requestElapsed, responseElapsed;
    int type, lane, server, block;
    boolean admitted, failed, partial;
}

private final java.util.IdentityHashMap<Agent,Job7> lab7Jobs=new java.util.IdentityHashMap<>();
private final double[] sums7=new double[120];
private final int[] queued7=new int[3];
private final Agent[] assigned7=new Agent[8];
private final boolean[] running7=new boolean[8], up7=new boolean[8], online7=new boolean[8];
private final double[] stateDue7=new double[8], lastUp7=new double[8], downSince7=new double[8];
private final double[] finishedRepairs7=new double[8];
private final java.util.ArrayList<Double> responseSamples7=new java.util.ArrayList<>();
private java.util.Random random7;
private int count7, rr7, active7, lastActive7, bootServer7=-1;
private double switchAt7=NEVER7, bootAt7=NEVER7, touched7, lastArrival7, lastCompletion7;
private long arrivals7, completions7, rejections7, serviceEntries7, queueExits7;
private boolean dispatchPending7;

private Config7 lab7Config() { return cases7[номерРежима]; }
private double lab7Exp(double mean) {
    if(random7==null) random7=new java.util.Random(lab7Config().seed);
    return -Math.log1p(-random7.nextDouble())*mean;
}
private double lab7Think() { return lab7Exp(2); }

private double lab7Rate(int type) {
    Config7 c=lab7Config();
    if(VARIANT7==4) return c.rate*(type==0 ? c.mix:1-c.mix);
    if(VARIANT7==5) return c.rate*(type==0 ? .65-c.mix : type==1 ? .35 : c.mix);
    return c.rate;
}

private Agent lab7New(int type) {
    Agent agent=new Agent();
    Job7 job=new Job7();
    job.type=Math.max(0,type);
    lab7Jobs.put(agent,job);
    return agent;
}

private Job7 lab7Job(Agent agent) {
    Job7 job=lab7Jobs.get(agent);
    if(job==null) throw new IllegalStateException("Lab 7: unknown PML agent");
    return job;
}

private void lab7StartModel() {
    Config7 c=lab7Config();
    random7=new java.util.Random(c.seed);
    count7=VARIANT7==10 ? c.upper : VARIANT7==12 ? c.servers+1 : c.servers;
    java.util.Arrays.fill(stateDue7,NEVER7);
    for(int i=0;i<count7;i++) {
        up7[i]=true;
        online7[i]=VARIANT7==12 ? i==0 : VARIANT7!=10 || i<c.servers;
        if(VARIANT7==11 || VARIANT7==12 && (i==0 || c.rule==1)) lab7NextFailure(i);
    }
    lab7PlanControl();
    lab7StartClients();
}

private int lab7Capacity() {
    int available=0;
    for(int i=0;i<count7;i++) if(up7[i] && online7[i]) available++;
    return available;
}

private void lab7Touch() {
    double t=time();
    double dt=Math.max(0,Math.min(t,END7)-Math.max(touched7,WARM7));
    touched7=t;
    if(dt==0) return;
    int waiting=0;
    for(int lane=0;lane<queued7.length;lane++) {
        waiting+=queued7[lane];
        if(VARIANT7==8) sums7[104+lane]+=dt*queued7[lane];
    }
    sums7[3]+=waiting*dt;
    int capacity=lab7Capacity();
    sums7[11]+=capacity*dt;
    if(capacity==0) sums7[12]+=dt;
    for(int s=0;s<count7;s++) {
        if(up7[s]) sums7[56+s]+=dt;
        if(running7[s]) { sums7[96+s]+=dt; sums7[7]+=dt; }
    }
}

private void lab7Arrival(Agent agent) {
    Job7 j=lab7Job(agent);
    Config7 c=lab7Config();
    j.arrival=time(); j.wait=0; j.processing=0;
    j.requestElapsed=0; j.responseElapsed=0;
    j.admitted=false; j.failed=false; j.partial=false;
    arrivals7++;
    lastArrival7=time();
    if(time()>=WARM7) sums7[0]++;
    double mean=c.scale;
    if(VARIANT7==4) mean=c.scale*(j.type==0 ? .8 : 1.2);
    if(VARIANT7==5) mean=c.scale*(j.type==0 ? .5 : j.type==1 ? 1.5 : 4);
    if(VARIANT7==6) {
        double u=lab7Exp(1);
        j.type=u<-Math.log(.55) ? 0 : u<-Math.log(.15) ? 1 : 2;
        mean=j.type==0 ? .4 : j.type==1 ? 1.2 : 3.5;
    }
    j.lane=VARIANT7==8 ? lab7ChooseLane() : 0;
    if(VARIANT7==8 && c.mix>0) mean*=j.lane==0 ? .8 : j.lane==1 ? 1 : 1.4;
    j.work=j.remaining=lab7Exp(mean);
    if(VARIANT7==9) {
        j.request=lab7Exp(c.net);
        j.response=lab7Exp(c.net);
    }
}

private void lab7NetworkStart(Agent agent) { lab7Job(agent).networkStart=time(); }

private void lab7NetworkEnd(Agent agent,boolean request) {
    Job7 j=lab7Job(agent);
    if(request) j.requestElapsed=time()-j.networkStart;
    else j.responseElapsed=time()-j.networkStart;
}

private int lab7ChooseLane() {
    int rule=lab7Config().rule;
    if(rule==0) return random7.nextInt(3);
    if(rule==1) return rr7++%3;
    int lane=0;
    for(int i=1;i<3;i++) {
        int score=queued7[i]+(rule==2 && assigned7[i]!=null ? 1:0);
        int best=queued7[lane]+(rule==2 && assigned7[lane]!=null ? 1:0);
        if(score<best || score==best && assigned7[lane]!=null && assigned7[i]==null) lane=i;
    }
    return lane;
}

private boolean lab7Free(int s) { return online7[s] && up7[s] && assigned7[s]==null; }

private boolean lab7CanStart(int lane) {
    if(VARIANT7==8) return lab7Free(lane);
    for(int i=0;i<count7;i++) if(lab7Free(i)) return true;
    return false;
}

private boolean lab7Allowed(Agent agent) {
    int lane=lab7Job(agent).lane;
    if(VARIANT7==12 && lab7Capacity()==0) return false;
    return queued7[lane]<lab7Config().buffer || queued7[lane]==0 && lab7CanStart(lane);
}

private int lab7Port(Agent agent) {
    Job7 j=lab7Job(agent);
    if(VARIANT7==8) return lab7Allowed(agent) ? j.lane : 3;
    return VARIANT7==10 ? Math.min(j.server,2) : j.server;
}

private void lab7Wake() {
    if(!dispatchPending7) { dispatchPending7=true; назначить7.restart(0); }
}

private void lab7Queued(Agent agent,int lane) {
    lab7Touch();
    Job7 j=lab7Job(agent);
    if(j.lane!=lane) throw new IllegalStateException("Lab 7: wrong destination queue");
    j.queuedAt=time();
    j.server=-1;
    if(!j.admitted) {
        j.admitted=true;
        if(time()>=WARM7) {
            sums7[8]++;
            if(queued7[lane]>0 || !lab7CanStart(lane)) sums7[9]++;
        }
    }
    queued7[lane]++;
    lab7Wake();
}

private void lab7Dequeued(Agent agent,int lane) {
    lab7Touch();
    queued7[lane]--;
    if(queued7[lane]<0) throw new IllegalStateException("Lab 7: negative queue size");
    Job7 j=lab7Job(agent);
    j.wait+=time()-j.queuedAt;
    queueExits7++;
}

private boolean lab7Preferred(Job7 a,Job7 b) {
    if(VARIANT7==6 && lab7Config().rule==1) return a.work<b.work;
    if(VARIANT7==4 || VARIANT7==6 && lab7Config().rule==2) return a.type<b.type;
    return false;
}

private void lab7Dispatch() {
    dispatchPending7=false;
    for(int s=0;s<count7;s++) {
        if(!lab7Free(s)) continue;
        var q=lab7Queue(VARIANT7==8 ? s:0);
        Agent next=null;
        boolean priority=VARIANT7==4 || VARIANT7==6 && (lab7Config().rule==1 || lab7Config().rule==2);
        for(int i=0; i<q.size(); i++) {
            Agent candidate=(Agent)q.get(i);
            Job7 job=lab7Job(candidate);
            if(job.server>=0) continue;
            if(next==null || lab7Preferred(job,lab7Job(next))) next=candidate;
            if(!priority) break;
        }
        if(next==null) continue;
        lab7Job(next).server=s;
        assigned7[s]=next;
        if(!q.free(next)) throw new IllegalStateException("Lab 7: Wait did not release its assigned agent");
    }
    if(time()>=WARM7) sums7[23]=Math.max(sums7[23],queued7[0]+queued7[1]+queued7[2]);
    if(VARIANT7==10) lab7Scale();
}

private double lab7Duration(Agent agent) {
    Job7 j=lab7Job(agent);
    return VARIANT7==6 && lab7Config().rule==3 ? Math.min(j.remaining,lab7Config().quantum) : j.remaining;
}

private void lab7Start(Agent agent,int block) {
    lab7Touch();
    Job7 j=lab7Job(agent);
    if(assigned7[j.server]!=agent || running7[j.server])
        throw new IllegalStateException("Lab 7: processing without an assigned server");
    j.block=block;
    j.started=time();
    j.duration=lab7Duration(agent);
    j.partial=j.remaining>j.duration+1e-8;
    j.failed=false;
    running7[j.server]=true;
    serviceEntries7++;
}

private boolean lab7Successful(Agent agent) {
    Job7 j=lab7Job(agent);
    return !j.failed && !j.partial;
}

private void lab7Served(Agent agent) {
    lab7Touch();
    Job7 j=lab7Job(agent);
    int s=j.server;
    running7[s]=false; assigned7[s]=null;
    double elapsed=time()-j.started;
    j.processing+=elapsed;
    j.remaining=Math.max(0,j.remaining-elapsed);
    if(time()>=WARM7) {
        if(j.partial) sums7[10]++;
        else if(!j.failed) { sums7[40+s]++; sums7[48+s]+=j.processing; }
    }
    lab7Wake();
}

private void lab7Complete(Agent agent,boolean dispose) {
    Job7 j=lab7Job(agent);
    completions7++;
    lastCompletion7=time();
    if(time()>=WARM7) {
        double response=time()-j.arrival;
        sums7[2]++; sums7[4]+=j.wait; sums7[5]+=response; sums7[6]+=j.processing;
        sums7[14+j.type]++; sums7[17+j.type]+=j.wait;
        sums7[30]+=j.requestElapsed; sums7[31]+=j.responseElapsed;
        if(номерРежима==0) {
            гистДанные7.add(response);
            responseSamples7.add(response);
        }
    }
    if(dispose) lab7Jobs.remove(agent);
}

private void lab7Reject(Agent agent,boolean dispose) {
    Job7 j=lab7Job(agent);
    rejections7++;
    if(time()>=WARM7) {
        sums7[1]++;
        if(j.failed) sums7[80+j.server]++;
        else sums7[13]++;
    }
    if(dispose) lab7Jobs.remove(agent);
}

private void lab7NextFailure(int i) {
    stateDue7[i]=time()+lab7Exp(VARIANT7==12 && i>0 ? 700 : lab7Config().mtbf);
}

private void lab7PlanControl() {
    double next=Math.min(bootAt7,switchAt7);
    for(int s=0;s<count7;s++) next=Math.min(next,stateDue7[s]);
    if(next<END7) lab7SetControl(Math.max(0,next-time()));
}

private int lab7Standby() {
    for(int s=0;s<count7;s++) if(up7[s]) return s;
    return -1;
}

private void lab7Control() {
    lab7Touch();
    double t=time();
    Config7 c=lab7Config();
    for(int s=0;s<count7;s++) if(stateDue7[s]<=t+1e-8) {
        if(up7[s]) {
            up7[s]=false; downSince7[s]=t;
            if(t>=WARM7) { sums7[64+s]++; sums7[88+s]+=t-Math.max(WARM7,lastUp7[s]); }
            if(running7[s]) {
                Agent agent=assigned7[s];
                Job7 j=lab7Job(agent);
                j.failed=true;
                lab7ServerBlock(j.block).stopDelay(agent);
            }
            if(VARIANT7==12 && s==active7) { online7[s]=false; active7=-1; }
            stateDue7[s]=t+lab7Exp(c.mttr);
        } else {
            up7[s]=true; lastUp7[s]=t;
            if(t>=WARM7) { sums7[72+s]+=t-Math.max(WARM7,downSince7[s]); finishedRepairs7[s]++; }
            if(VARIANT7!=12 || c.rule==1 || s==0) lab7NextFailure(s);
            else stateDue7[s]=NEVER7;
        }
    }
    if(bootAt7<=t+1e-8) {
        online7[bootServer7]=true; bootServer7=-1; bootAt7=NEVER7;
    }
    if(switchAt7<=t+1e-8) {
        switchAt7=NEVER7;
        int target=lab7Standby();
        if(target>=0) {
            if(t>=WARM7 && target!=lastActive7) {
                sums7[20]++;
                sums7[21]+=c.sw;
            }
            online7[target]=true; active7=target; lastActive7=target;
            if(c.rule==0 && target>0) lab7NextFailure(target);
        }
    }
    if(VARIANT7==12 && active7<0 && switchAt7==NEVER7) {
        int target=lab7Standby();
        if(target>=0) switchAt7=t+(target==lastActive7 ? 0:c.sw);
    }
    if(VARIANT7==12 && t>=WARM7 && lab7Capacity()==0 && downSystem7==false) sums7[22]++;
    if(VARIANT7==12) downSystem7=lab7Capacity()==0;
    lab7PlanControl();
    lab7Wake();
}

private boolean downSystem7;

private void lab7Scale() {
    Config7 c=lab7Config();
    lab7Touch();
    if(queued7[0]>=c.threshold && bootServer7<0) {
        for(int s=c.servers;s<count7;s++) if(!online7[s]) {
            bootServer7=s; bootAt7=time()+2; lab7PlanControl(); return;
        }
    }
    if(queued7[0]<=1) {
        for(int s=count7-1;s>=c.servers;s--) if(online7[s] && assigned7[s]==null) {
            online7[s]=false;
            return;
        }
    }
}

public double lab7Result(int i) {
    lab7Touch();
    double observed=Math.max(1,Math.min(time(),END7)-WARM7);
    if(i==3 || i==11 || i==24) return sums7[i==24 ? 2:i]/observed;
    if(i==4 || i==5 || i==6 || i==30 || i==31) return sums7[i]/Math.max(1,sums7[2]);
    if(i==7) return sums7[7]/Math.max(1,sums7[11]);
    if(i==9) return sums7[9]/Math.max(1,sums7[8]);
    if(i==12) return 1-sums7[12]/observed;
    if(i>=17 && i<=19) return sums7[i]/Math.max(1,sums7[i-3]);
    if(i==21) return sums7[21]/Math.max(1,sums7[20]);
    if(i==25) return sums7[13]/Math.max(1,sums7[8]+sums7[13]);
    if(i==26) {
        double variance=0;
        for(int s=0;s<count7;s++) {
            double diff=sums7[96+s]/observed-lab7Result(7);
            variance+=diff*diff/count7;
        }
        return variance;
    }
    if(i==27) return sums7[12]/observed;
    if(i==28) return sums7[12]/Math.max(1,sums7[22]);
    if(i>=32 && i<40) return sums7[96+i-32]/observed;
    if(i>=48 && i<56) return sums7[i]/Math.max(1,sums7[i-8]);
    if(i>=56 && i<64 || i>=104 && i<112) return sums7[i]/observed;
    if(i>=72 && i<80) return sums7[i]/Math.max(1,finishedRepairs7[i-72]);
    if(i>=88 && i<96) return sums7[i]/Math.max(1,sums7[i-24]);
    return sums7[i];
}

public long lab7Arrivals() { return arrivals7; }
public java.util.List<Double> lab7ResponseSamples() { return responseSamples7; }
public int lab7Seed() { return lab7Config().seed; }
public long lab7Exits() { return completions7+rejections7; }
public long lab7QueuedOut() { return queueExits7; }
public long lab7Starts() { return serviceEntries7; }
public long lab7InSystem() { return lab7Jobs.size()-lab7IdleClients(); }
public double lab7Clock() { return time(); }
public double lab7LastArrival() { return lastArrival7; }
public double lab7LastCompletion() { return lastCompletion7; }
