a=load('inputs.mat');
out=[];
for i=1:5
 for k=[1 7]
  p=10.^((46-30-a.loss(:,1:k*3,i))/10).*double(a.g(:,1:k*3,i));
  s=max(p,[],2);
  noise=1.380649e-23*290*a.bw(i)*10^(9/10);
  gamma=s./((sum(p,2)-s)+noise);
  rates=a.bw(i)*log2(1+gamma)/1e6;
  out=[out;i k mean(gamma>=0.1)*100 median(10*log10(gamma)) median(rates) max(abs(rates-a.ref(:,1+(k==7),i)))];
 end
end
writematrix(out,'radio_check.csv');disp(out)
